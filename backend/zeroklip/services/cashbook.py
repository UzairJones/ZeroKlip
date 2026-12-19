"""Cashbook: bank receipts and payments that are not customer/supplier settlements
(bank charges, interest, SARS payments, sundry income...), and transfers between accounts.

Line amounts are VAT-inclusive, as they appear on the bank statement.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import Account, BankAccount, CashbookEntry, CashbookLine, TaxCode
from zeroklip.money import money
from zeroklip.services import numbering, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company
from zeroklip.services.ledger import add_taxed_line, split_vat

SEQUENCE = {"RECEIPT": "CB_RECEIPT", "PAYMENT": "CB_PAYMENT", "TRANSFER": "CB_TRANSFER"}


def _bank(db: Session, bank_id: int) -> BankAccount:
    bank = db.get(BankAccount, bank_id)
    if bank is None or not bank.is_active:
        raise Invalid("Choose an active bank account")
    return bank


def save(db: Session, actor: Actor, data, entry_id: int | None = None) -> CashbookEntry:
    if data.kind not in ("RECEIPT", "PAYMENT"):
        raise Invalid("A cashbook entry is a RECEIPT or a PAYMENT (use a transfer between bank accounts)")
    bank = _bank(db, data.bank_account_id)
    if entry_id is None:
        entry = CashbookEntry(kind=data.kind, status="DRAFT", created_by_id=actor.user_id)
    else:
        entry = db.get(CashbookEntry, entry_id)
        if entry is None:
            raise NotFound("Cashbook entry not found")
        if entry.status != "DRAFT":
            raise Conflict("Posted entries cannot be changed; reverse them instead")
        entry.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it
        entry.kind = data.kind
        entry.lines.clear()
        db.flush()
    if not data.lines:
        raise Invalid("Add at least one line")
    entry.bank_account_id = bank.id
    entry.entry_date = data.entry_date
    entry.payee = data.payee
    entry.reference = data.reference
    entry.description = data.description
    total = Decimal(0)
    for index, line in enumerate(data.lines, start=1):
        account = db.get(Account, line.account_id)
        if account is None or not account.is_active:
            raise Invalid(f"Line {index}: choose an active account")
        if account.is_control:
            raise Invalid(f"Line {index}: use a customer receipt or supplier payment for {account.name}")
        if account.sub_type in ("BANK", "CREDIT_CARD"):
            raise Invalid(f"Line {index}: use a transfer to move money between bank accounts")
        if line.amount <= 0:
            raise Invalid(f"Line {index}: the amount must be more than zero")
        code = db.get(TaxCode, line.tax_code_id) if line.tax_code_id else None
        if code is not None and code.tax_only and account.sub_type != "VAT":
            raise Invalid(f"Line {index}: {code.code} carries VAT only and must go to a VAT account")
        net, tax = split_vat(line.amount, code)
        entry.lines.append(CashbookLine(line_no=index, account_id=account.id, description=line.description,
                                        amount=money(line.amount), tax_code_id=code.id if code else None,
                                        tax_amount=tax, net_amount=net, cost_centre_id=line.cost_centre_id))
        total += money(line.amount)
    entry.total = total
    if entry.id is None:
        db.add(entry)
    db.flush()
    record(db, actor, "save", "cashbook", entry.id, f"Saved draft cashbook {entry.kind.lower()} of {total}")
    return entry


def post(db: Session, actor: Actor, entry_id: int) -> CashbookEntry:
    entry = db.get(CashbookEntry, entry_id)
    if entry is None:
        raise NotFound("Cashbook entry not found")
    if entry.status != "DRAFT":
        raise Conflict("This entry is already posted")
    company = get_company(db)
    if company.segregation_of_duties and entry.created_by_id == actor.user_id:
        raise Forbidden("Segregation of duties is on: another user must post an entry you captured")
    bank = _bank(db, entry.bank_account_id)
    entry.number = numbering.next_number(db, SEQUENCE[entry.kind])
    draft = posting.Draft()
    description = entry.description or entry.payee or entry.kind.capitalize()
    money_in = entry.kind == "RECEIPT"
    draft.add(bank.account_id, entry.total if money_in else -entry.total, description=description)
    for line in entry.lines:
        code = db.get(TaxCode, line.tax_code_id) if line.tax_code_id else None
        add_taxed_line(db, draft, account_id=line.account_id,
                       signed_amount=-line.amount if money_in else line.amount, code=code,
                       kind="receipt" if money_in else "payment", description=line.description or description,
                       cost_centre_id=line.cost_centre_id, reference=entry.number)
    txn = posting.post(db, actor, txn_date=entry.entry_date, source_type=f"cashbook_{entry.kind.lower()}",
                       source_id=entry.id, description=f"{entry.number} {description}"[:300], lines=draft.lines,
                       vat=draft.vat, reference=entry.reference or entry.number)
    entry.status = "POSTED"
    entry.gl_transaction_id = txn.id
    entry.posted_by_id = actor.user_id
    entry.posted_at = utcnow()
    return entry


def transfer(db: Session, actor: Actor, *, from_bank_id: int, to_bank_id: int, amount: Decimal, on: date,
             reference: str | None, description: str | None) -> CashbookEntry:
    if from_bank_id == to_bank_id:
        raise Invalid("Choose two different bank accounts")
    source, target = _bank(db, from_bank_id), _bank(db, to_bank_id)
    amount = money(amount)
    if amount <= 0:
        raise Invalid("The amount must be more than zero")
    entry = CashbookEntry(kind="TRANSFER", status="POSTED", bank_account_id=source.id, to_bank_account_id=target.id,
                          entry_date=on, reference=reference,
                          description=description or f"Transfer {source.name} to {target.name}",
                          total=amount, created_by_id=actor.user_id, posted_by_id=actor.user_id,
                          posted_at=utcnow())
    entry.number = numbering.next_number(db, "CB_TRANSFER")
    db.add(entry)
    db.flush()
    draft = posting.Draft()
    draft.debit(target.account_id, amount, description=entry.description)
    draft.credit(source.account_id, amount, description=entry.description)
    txn = posting.post(db, actor, txn_date=on, source_type="cashbook_transfer", source_id=entry.id,
                       description=f"{entry.number} {entry.description}"[:300], lines=draft.lines,
                       reference=reference or entry.number)
    entry.gl_transaction_id = txn.id
    return entry


def reverse(db: Session, actor: Actor, entry_id: int, on: date, reason: str) -> CashbookEntry:
    entry = db.get(CashbookEntry, entry_id)
    if entry is None:
        raise NotFound("Cashbook entry not found")
    if entry.status != "POSTED":
        raise Conflict("Only posted entries can be reversed")
    txn = posting.reverse(db, actor, entry.gl_transaction_id, reversal_date=on,
                          description=f"Reversal of {entry.number}: {reason}"[:300])
    entry.status = "REVERSED"
    entry.reversal_gl_transaction_id = txn.id
    record(db, actor, "reverse", "cashbook", entry.id, f"Reversed {entry.number}", {"reason": reason})
    return entry


def delete(db: Session, actor: Actor, entry_id: int) -> None:
    entry = db.get(CashbookEntry, entry_id)
    if entry is None:
        raise NotFound("Cashbook entry not found")
    if entry.status != "DRAFT":
        raise Conflict("Posted entries cannot be deleted; reverse them instead")
    record(db, actor, "delete", "cashbook", entry.id, "Deleted draft cashbook entry")
    db.delete(entry)
