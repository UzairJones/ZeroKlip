"""Chart of accounts maintenance and general journals."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import (
    Account,
    AssetCategory,
    BankAccount,
    DocumentLine,
    GLLine,
    Item,
    JournalEntry,
    JournalLine,
    PayItem,
    TaxCode,
)
from zeroklip.models.ledger import SUB_TYPES
from zeroklip.money import ZERO, money, tax_from_inclusive
from zeroklip.services import numbering, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company, system_account

# ---------------------------------------------------------------- accounts


def validate_type(account_type: str, sub_type: str) -> None:
    if account_type not in SUB_TYPES:
        raise Invalid(f"Account type must be one of {', '.join(SUB_TYPES)}")
    if sub_type not in SUB_TYPES[account_type]:
        raise Invalid(f"For {account_type} accounts the category must be one of {', '.join(SUB_TYPES[account_type])}")


def account_in_use(db: Session, account_id: int) -> bool:
    checks = [
        select(GLLine.id).where(GLLine.account_id == account_id),
        select(JournalLine.id).where(JournalLine.account_id == account_id),
        select(DocumentLine.id).where(DocumentLine.account_id == account_id),
        select(BankAccount.id).where(BankAccount.account_id == account_id),
        select(Item.id).where((Item.income_account_id == account_id) | (Item.expense_account_id == account_id)),
        select(AssetCategory.id).where(
            (AssetCategory.asset_account_id == account_id) | (AssetCategory.accumulated_account_id == account_id)
            | (AssetCategory.expense_account_id == account_id)),
        select(PayItem.id).where((PayItem.account_id == account_id) | (PayItem.liability_account_id == account_id)),
    ]
    return any(db.execute(q.limit(1)).first() for q in checks)


def create_account(db: Session, actor: Actor, data) -> Account:
    validate_type(data.account_type, data.sub_type)
    if db.execute(select(Account.id).where(Account.code == data.code)).first():
        raise Conflict(f"Account code {data.code} already exists")
    account = Account(code=data.code, name=data.name, account_type=data.account_type, sub_type=data.sub_type,
                      description=data.description, default_tax_code_id=data.default_tax_code_id,
                      tax_non_deductible=data.tax_non_deductible, is_active=True)
    db.add(account)
    db.flush()
    record(db, actor, "create", "account", account.id, f"Created account {account.code} {account.name}")
    return account


def update_account(db: Session, actor: Actor, account_id: int, data) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise NotFound("Account not found")
    sent = data.model_dump(exclude_unset=True)
    if "code" in sent and sent["code"] != account.code:
        if db.execute(select(Account.id).where(Account.code == sent["code"])).first():
            raise Conflict(f"Account code {sent['code']} already exists")
    new_type = sent.get("account_type", account.account_type)
    new_sub = sent.get("sub_type", account.sub_type)
    if (new_type, new_sub) != (account.account_type, account.sub_type):
        if account.is_system:
            raise Conflict("The type of a system (control) account cannot change")
        validate_type(new_type, new_sub)
        if new_type != account.account_type and account_in_use(db, account.id):
            raise Conflict("This account has transactions; its type cannot change (only its category)")
    if sent.get("is_active") is False:
        if account.is_system:
            raise Conflict("System accounts cannot be deactivated")
        if db.execute(select(BankAccount.id).where(BankAccount.account_id == account.id,
                                                   BankAccount.is_active.is_(True))).first():
            raise Conflict("Deactivate the bank account that uses this ledger account first")
    for key, value in sent.items():
        setattr(account, key, value)
    record(db, actor, "update", "account", account.id, f"Updated account {account.code}",
           {"changed": sorted(sent)})
    return account


def delete_account(db: Session, actor: Actor, account_id: int) -> None:
    account = db.get(Account, account_id)
    if account is None:
        raise NotFound("Account not found")
    if account.is_system:
        raise Conflict("System accounts cannot be deleted")
    if account_in_use(db, account.id):
        raise Conflict("This account is in use; deactivate it instead")
    record(db, actor, "delete", "account", account.id, f"Deleted account {account.code} {account.name}")
    db.delete(account)


# ---------------------------------------------------------------- VAT splitting (shared)


def split_vat(amount: Decimal, code: TaxCode | None) -> tuple[Decimal, Decimal]:
    """(net, vat) for a VAT-inclusive amount."""
    if code is None or code.tax_only:
        return money(amount), ZERO
    tax = tax_from_inclusive(amount, code.rate)
    return money(amount) - tax, tax


def vat_account_for(db: Session, code: TaxCode) -> Account:
    return system_account(db, "VAT_OUTPUT" if code.direction == "OUTPUT" else "VAT_INPUT")


def add_taxed_line(db: Session, draft: posting.Draft, *, account_id: int, signed_amount: Decimal,
                   code: TaxCode | None, kind: str, description: str | None, cost_centre_id: int | None = None,
                   customer_id: int | None = None, supplier_id: int | None = None,
                   reference: str | None = None) -> None:
    """Add a VAT-inclusive line (+ debit / - credit), splitting out VAT by tax code.

    VAT entry sign: positive means the code's normal direction (a sale for an
    OUTPUT code, a purchase for an INPUT code).
    """
    if code is None:
        draft.add(account_id, signed_amount, description=description, cost_centre_id=cost_centre_id)
        return
    if code.tax_only:
        account = db.get(Account, account_id)
        if account is None or account.sub_type != "VAT":
            raise Invalid(f"Tax code {code.code} carries VAT only: post it to a VAT account")
        draft.add(account_id, signed_amount, description=description, tax_code_id=code.id)
        normal = -signed_amount if code.direction == "OUTPUT" else signed_amount
        draft.vat.append(posting.Vat(tax_code_id=code.id, kind=kind, base_amount=ZERO, tax_amount=normal,
                                     vat_account_id=account_id, customer_id=customer_id,
                                     supplier_id=supplier_id, reference=reference))
        return
    sign = Decimal(1) if signed_amount >= 0 else Decimal(-1)
    net, tax = split_vat(abs(signed_amount), code)
    if code.direction == "INPUT" and not code.claimable:
        draft.add(account_id, signed_amount, description=description, tax_code_id=code.id,
                  cost_centre_id=cost_centre_id)
        return
    vat_account = vat_account_for(db, code)
    draft.add(account_id, sign * net, description=description, tax_code_id=code.id, cost_centre_id=cost_centre_id)
    draft.add(vat_account.id, sign * tax, description=description, tax_code_id=code.id)
    normal_sign = -sign if code.direction == "OUTPUT" else sign
    draft.vat.append(posting.Vat(tax_code_id=code.id, kind=kind, base_amount=normal_sign * net,
                                 tax_amount=normal_sign * tax, vat_account_id=vat_account.id,
                                 customer_id=customer_id, supplier_id=supplier_id, reference=reference))


# ---------------------------------------------------------------- journals


def _check_journal_lines(db: Session, lines, opening: bool) -> None:
    if len(lines) < 2:
        raise Invalid("A journal needs at least two lines")
    for index, line in enumerate(lines, start=1):
        account = db.get(Account, line.account_id)
        if account is None or not account.is_active:
            raise Invalid(f"Line {index}: choose an active account")
        if account.is_control:
            raise Invalid(f"Line {index}: {account.name} is a control account; use customer/supplier "
                          "documents (or opening-balance invoices) instead of a journal")
        if (line.debit or ZERO) and (line.credit or ZERO):
            raise Invalid(f"Line {index}: enter a debit or a credit, not both")
        if not (line.debit or ZERO) and not (line.credit or ZERO):
            raise Invalid(f"Line {index}: enter an amount")
        if opening and line.tax_code_id:
            raise Invalid(f"Line {index}: opening balances carry no VAT code")


def save_journal(db: Session, actor: Actor, data, journal_id: int | None = None) -> JournalEntry:
    if journal_id is None:
        journal = JournalEntry(created_by_id=actor.user_id, status="DRAFT")
    else:
        journal = db.get(JournalEntry, journal_id)
        if journal is None:
            raise NotFound("Journal not found")
        if journal.status != "DRAFT":
            raise Conflict("Only draft journals can be changed")
        journal.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it
    _check_journal_lines(db, data.lines, data.is_opening_balance)
    journal.journal_date = data.journal_date
    journal.reference = data.reference
    journal.description = data.description
    journal.is_opening_balance = data.is_opening_balance
    if journal.id is not None:
        journal.lines.clear()
        db.flush()
    for number, line in enumerate(data.lines, start=1):
        journal.lines.append(JournalLine(
            line_no=number, account_id=line.account_id, description=line.description,
            debit=money(line.debit or ZERO), credit=money(line.credit or ZERO), tax_code_id=line.tax_code_id,
            cost_centre_id=line.cost_centre_id,
        ))
    if journal.id is None:
        db.add(journal)
    db.flush()
    record(db, actor, "save", "journal", journal.id, f"Saved draft journal: {journal.description[:80]}")
    return journal


def post_journal(db: Session, actor: Actor, journal_id: int) -> JournalEntry:
    journal = db.get(JournalEntry, journal_id)
    if journal is None:
        raise NotFound("Journal not found")
    if journal.status != "DRAFT":
        raise Conflict("This journal is already posted")
    company = get_company(db)
    if company.segregation_of_duties and journal.created_by_id == actor.user_id:
        raise Forbidden("Segregation of duties is on: another user must post a journal you captured")
    _check_journal_lines(db, journal.lines, journal.is_opening_balance)
    journal.number = numbering.next_number(db, "JOURNAL")
    draft = posting.Draft()
    for line in journal.lines:
        code = db.get(TaxCode, line.tax_code_id) if line.tax_code_id else None
        signed = (line.debit or ZERO) - (line.credit or ZERO)
        add_taxed_line(db, draft, account_id=line.account_id, signed_amount=signed, code=code, kind="journal",
                       description=line.description or journal.description, cost_centre_id=line.cost_centre_id,
                       reference=journal.number)
    if draft.difference != 0:
        raise Invalid(f"The journal does not balance (difference {draft.difference})")
    txn = posting.post(
        db, actor, txn_date=journal.journal_date,
        source_type="opening" if journal.is_opening_balance else "journal", source_id=journal.id,
        description=journal.description, lines=draft.lines, vat=draft.vat, reference=journal.number,
    )
    journal.status = "POSTED"
    journal.gl_transaction_id = txn.id
    journal.posted_by_id = actor.user_id
    journal.posted_at = utcnow()
    return journal


def reverse_journal(db: Session, actor: Actor, journal_id: int, reversal_date: date) -> JournalEntry:
    journal = db.get(JournalEntry, journal_id)
    if journal is None:
        raise NotFound("Journal not found")
    if journal.status != "POSTED" or journal.gl_transaction_id is None:
        raise Conflict("Only posted journals can be reversed")
    txn = posting.reverse(db, actor, journal.gl_transaction_id, reversal_date=reversal_date,
                          description=f"Reversal of journal {journal.number}: {journal.description}")
    journal.status = "REVERSED"
    journal.reversal_gl_transaction_id = txn.id
    return journal


def delete_journal(db: Session, actor: Actor, journal_id: int) -> None:
    journal = db.get(JournalEntry, journal_id)
    if journal is None:
        raise NotFound("Journal not found")
    if journal.status != "DRAFT":
        raise Conflict("Posted journals cannot be deleted; reverse them instead")
    record(db, actor, "delete", "journal", journal.id, f"Deleted draft journal: {journal.description[:80]}")
    db.delete(journal)
