"""The posting engine: the only code that writes to the general ledger.

Every module (invoices, payments, cashbook, depreciation, payroll, loans...)
builds a list of debit/credit lines and calls `post`. `post` enforces:
  - the date falls in an open period of an open financial year;
  - debits equal credits, to the cent;
  - accounts exist and are active;
  - customer/supplier control accounts carry the customer/supplier;
  - VAT entries are not dated inside an already-submitted VAT period.
Posted transactions are immutable; `reverse` posts the mirror image.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Account, GLLine, GLTransaction, VatEntry
from zeroklip.money import ZERO, money
from zeroklip.services import periods
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company


@dataclass
class Line:
    account_id: int
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    description: str | None = None
    customer_id: int | None = None
    supplier_id: int | None = None
    tax_code_id: int | None = None
    cost_centre_id: int | None = None
    currency_code: str | None = None
    foreign_amount: Decimal | None = None


@dataclass
class Vat:
    tax_code_id: int
    kind: str  # sale | sale_credit | purchase | purchase_credit | bad_debt | receipt | payment | journal
    base_amount: Decimal
    tax_amount: Decimal
    vat_account_id: int | None = None
    customer_id: int | None = None
    supplier_id: int | None = None
    reference: str | None = None


@dataclass
class Draft:
    """Helper to accumulate lines; amounts may be signed (+ debit, - credit)."""

    lines: list[Line] = field(default_factory=list)
    vat: list[Vat] = field(default_factory=list)

    def add(self, account_id: int, amount: Decimal, **kwargs) -> None:
        amount = money(amount)
        if amount == 0:
            return
        if amount > 0:
            self.lines.append(Line(account_id=account_id, debit=amount, **kwargs))
        else:
            self.lines.append(Line(account_id=account_id, credit=-amount, **kwargs))

    def debit(self, account_id: int, amount: Decimal, **kwargs) -> None:
        self.add(account_id, amount, **kwargs)

    def credit(self, account_id: int, amount: Decimal, **kwargs) -> None:
        self.add(account_id, -money(amount), **kwargs)

    @property
    def difference(self) -> Decimal:
        return sum((l.debit for l in self.lines), ZERO) - sum((l.credit for l in self.lines), ZERO)


def _validate_lines(db: Session, lines: list[Line]) -> dict[int, Account]:
    if not lines:
        raise Invalid("A transaction needs at least one non-zero line")
    total_debit = ZERO
    total_credit = ZERO
    for index, line in enumerate(lines, start=1):
        for name in ("debit", "credit"):
            value = getattr(line, name)
            if value is None:
                setattr(line, name, ZERO)
                value = ZERO
            if value != money(value):
                raise Invalid(f"Line {index}: {name} has more than two decimals")
            if value < 0:
                raise Invalid(f"Line {index}: {name} cannot be negative")
        if line.debit and line.credit:
            raise Invalid(f"Line {index}: a line is either a debit or a credit, not both")
        total_debit += line.debit
        total_credit += line.credit
    if total_debit != total_credit:
        raise Invalid(f"Debits ({total_debit}) do not equal credits ({total_credit})")
    ids = {line.account_id for line in lines}
    accounts = {a.id: a for a in db.execute(select(Account).where(Account.id.in_(ids))).scalars()}
    for index, line in enumerate(lines, start=1):
        account = accounts.get(line.account_id)
        if account is None:
            raise Invalid(f"Line {index}: account {line.account_id} does not exist")
        if not account.is_active:
            raise Invalid(f"Line {index}: account {account.code} {account.name} is inactive")
        if account.system_key == "AR_CONTROL" and not line.customer_id:
            raise Invalid(f"Line {index}: the customer control account needs a customer")
        if account.system_key == "AP_CONTROL" and not line.supplier_id:
            raise Invalid(f"Line {index}: the supplier control account needs a supplier")
    return accounts


# The VAT accounts: once a VAT period is submitted, nothing dated in it may change them, whether through a
# VAT code or a line straight to the account (the VAT transfer that submission itself posts excepted).
VAT_ACCOUNT_KEYS = {"VAT_OUTPUT", "VAT_INPUT", "VAT_CONTROL"}


def post(
    db: Session,
    actor: Actor,
    *,
    txn_date: date,
    source_type: str,
    source_id: int | None,
    description: str,
    lines: list[Line],
    vat: list[Vat] | tuple = (),
    reference: str | None = None,
    reverses_id: int | None = None,
    audit: bool = True,
) -> GLTransaction:
    period = periods.assert_postable(db, txn_date)
    lines = [l for l in lines if (l.debit or ZERO) != 0 or (l.credit or ZERO) != 0]
    accounts = _validate_lines(db, lines)
    vat = [v for v in vat if v.base_amount or v.tax_amount]
    touches_vat_accounts = any(a.system_key in VAT_ACCOUNT_KEYS for a in accounts.values())
    if (vat or touches_vat_accounts) and source_type != "vat_transfer":
        company = get_company(db)
        if company.vat_lock_date and txn_date <= company.vat_lock_date:
            raise Invalid(
                f"VAT has already been submitted up to {company.vat_lock_date.isoformat()}. "
                "Date this transaction after that (SARS lets you correct it in the current period)."
            )
    txn = GLTransaction(
        txn_date=txn_date, period_id=period.id, source_type=source_type, source_id=source_id,
        reference=reference, description=description[:300], reverses_id=reverses_id,
        created_by_id=actor.user_id,
    )
    db.add(txn)
    db.flush()
    for number, line in enumerate(lines, start=1):
        db.add(GLLine(
            transaction_id=txn.id, line_no=number, account_id=line.account_id,
            debit=line.debit or ZERO, credit=line.credit or ZERO,
            description=(line.description or description)[:300],
            customer_id=line.customer_id, supplier_id=line.supplier_id, tax_code_id=line.tax_code_id,
            cost_centre_id=line.cost_centre_id, currency_code=line.currency_code,
            foreign_amount=line.foreign_amount,
        ))
    for entry in vat:
        db.add(VatEntry(
            transaction_id=txn.id, entry_date=txn_date, tax_code_id=entry.tax_code_id, kind=entry.kind,
            base_amount=money(entry.base_amount), tax_amount=money(entry.tax_amount),
            vat_account_id=entry.vat_account_id, customer_id=entry.customer_id,
            supplier_id=entry.supplier_id, reference=entry.reference or reference,
        ))
    db.flush()
    if audit:
        total = sum((l.debit for l in lines), ZERO)
        record(db, actor, "post", "gl_transaction", txn.id,
               f"Posted {source_type} {reference or ''} {total} on {txn_date.isoformat()}".replace("  ", " "),
               {"source_type": source_type, "source_id": source_id, "total": total})
    return txn


def reverse(
    db: Session,
    actor: Actor,
    txn_id: int,
    *,
    reversal_date: date,
    description: str | None = None,
    source_type: str | None = None,
) -> GLTransaction:
    original = db.get(GLTransaction, txn_id)
    if original is None:
        raise NotFound("Transaction not found")
    if original.reverses_id is not None:
        raise Conflict("A reversal cannot itself be reversed; post a new transaction instead")
    already = db.execute(select(GLTransaction.id).where(GLTransaction.reverses_id == txn_id)).first()
    if already:
        raise Conflict(f"Transaction {txn_id} has already been reversed")
    if reversal_date < original.txn_date:
        raise Invalid("A reversal cannot be dated before the transaction it reverses")
    lines = [
        Line(account_id=l.account_id, debit=l.credit, credit=l.debit, description=l.description,
             customer_id=l.customer_id, supplier_id=l.supplier_id, tax_code_id=l.tax_code_id,
             cost_centre_id=l.cost_centre_id, currency_code=l.currency_code,
             foreign_amount=(-l.foreign_amount if l.foreign_amount is not None else None))
        for l in original.lines
    ]
    entries = db.execute(select(VatEntry).where(VatEntry.transaction_id == txn_id)).scalars().all()
    vat = [
        Vat(tax_code_id=e.tax_code_id, kind=e.kind, base_amount=-e.base_amount, tax_amount=-e.tax_amount,
            vat_account_id=e.vat_account_id, customer_id=e.customer_id, supplier_id=e.supplier_id,
            reference=e.reference)
        for e in entries
    ]
    return post(
        db, actor, txn_date=reversal_date, source_type=source_type or original.source_type,
        source_id=original.source_id, description=description or f"Reversal of #{original.id}: {original.description}",
        lines=lines, vat=vat, reference=original.reference, reverses_id=original.id,
    )


def is_reversed(db: Session, txn_id: int) -> bool:
    return db.execute(select(GLTransaction.id).where(GLTransaction.reverses_id == txn_id)).first() is not None
