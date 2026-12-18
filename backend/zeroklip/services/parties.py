"""Customers (debtors) and suppliers (creditors)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Allocation, Currency, Customer, Document, GLLine, Payment, Supplier
from zeroklip.money import ZERO
from zeroklip.sa import validators as v
from zeroklip.services import numbering
from zeroklip.services.audit import Actor, record

PERSONAL_FIELDS = {"name", "contact_person", "email", "phone", "address", "city", "postal_code",
                   "vat_number", "registration_number", "notes", "bank_account_number", "bank_name",
                   "branch_code", "bank_account_type"}


def _validate(db: Session, data: dict) -> None:
    if data.get("vat_number"):
        problem = v.vat_number_problem(data["vat_number"])
        if problem:
            raise Invalid(f"VAT number: {problem}")
    if data.get("email"):
        problem = v.email_problem(data["email"])
        if problem:
            raise Invalid(problem)
    if data.get("branch_code"):
        problem = v.branch_code_problem(data["branch_code"])
        if problem:
            raise Invalid(problem)
    if data.get("bank_account_number"):
        problem = v.bank_account_problem(data["bank_account_number"])
        if problem:
            raise Invalid(problem)
    if data.get("currency_code"):
        currency = db.get(Currency, data["currency_code"])
        if currency is None or not currency.is_active:
            raise Invalid("Choose an active currency")


def model_for(kind: str):
    return Customer if kind == "customer" else Supplier


def create(db: Session, actor: Actor, kind: str, data) -> Customer | Supplier:
    model = model_for(kind)
    values = data.model_dump(exclude_unset=True)
    _validate(db, values)
    if not values.get("code"):
        values["code"] = numbering.next_number(db, kind.upper())
    elif db.execute(select(model.id).where(model.code == values["code"])).first():
        raise Conflict(f"A {kind} with code {values['code']} already exists")
    party = model(**values)
    db.add(party)
    db.flush()
    record(db, actor, "create", kind, party.id, f"Created {kind} {party.code}")
    return party


def update(db: Session, actor: Actor, kind: str, party_id: int, data) -> Customer | Supplier:
    model = model_for(kind)
    party = db.get(model, party_id)
    if party is None:
        raise NotFound(f"{kind.capitalize()} not found")
    if party.anonymized_at:
        raise Conflict(f"This {kind} has been anonymised and can no longer be edited")
    values = data.model_dump(exclude_unset=True)
    _validate(db, values)
    if "code" in values and values["code"] != party.code:
        if db.execute(select(model.id).where(model.code == values["code"])).first():
            raise Conflict(f"A {kind} with code {values['code']} already exists")
    if "currency_code" in values and values["currency_code"] != party.currency_code and has_history(db, kind, party.id):
        raise Conflict("The currency cannot change once documents exist; create a new account for the new currency")
    for key, value in values.items():
        if key == "bank_account_number" and value is not None and "•" in value:
            continue  # masked value sent back unchanged
        setattr(party, key, value)
    record(db, actor, "update", kind, party.id, f"Updated {kind} {party.code}", {"changed": sorted(values)})
    return party


def has_history(db: Session, kind: str, party_id: int) -> bool:
    column = Document.customer_id if kind == "customer" else Document.supplier_id
    pay_column = Payment.customer_id if kind == "customer" else Payment.supplier_id
    gl_column = GLLine.customer_id if kind == "customer" else GLLine.supplier_id
    return any(db.execute(q.limit(1)).first() for q in (
        select(Document.id).where(column == party_id),
        select(Payment.id).where(pay_column == party_id),
        select(GLLine.id).where(gl_column == party_id),
    ))


def delete(db: Session, actor: Actor, kind: str, party_id: int) -> None:
    model = model_for(kind)
    party = db.get(model, party_id)
    if party is None:
        raise NotFound(f"{kind.capitalize()} not found")
    if has_history(db, kind, party.id):
        raise Conflict(f"This {kind} has documents or transactions; deactivate it instead "
                       "(records must be kept for at least five years)")
    record(db, actor, "delete", kind, party.id, f"Deleted {kind} {party.code}")
    db.delete(party)


def ledger_balance(db: Session, kind: str, party_id: int, as_at: date | None = None) -> Decimal:
    """Rand balance on the control account: + = customer owes us / we owe the supplier."""
    from zeroklip.models import GLTransaction
    from zeroklip.services.company import system_account

    account = system_account(db, "AR_CONTROL" if kind == "customer" else "AP_CONTROL")
    column = GLLine.customer_id if kind == "customer" else GLLine.supplier_id
    query = (select(func.sum(GLLine.debit), func.sum(GLLine.credit))
             .join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
             .where(GLLine.account_id == account.id, column == party_id))
    if as_at:
        query = query.where(GLTransaction.txn_date <= as_at)
    debit, credit = db.execute(query).one()
    balance = (debit or ZERO) - (credit or ZERO)
    return balance if kind == "customer" else -balance


def foreign_balance(db: Session, kind: str, party_id: int) -> Decimal:
    """Balance in the party's own currency from open documents and payments."""
    from zeroklip.services import allocations

    total = ZERO
    for item in allocations.open_items(db, kind, party_id):
        total += item["outstanding"] * item["sign"]
    return total


__all__ = ["create", "update", "delete", "has_history", "ledger_balance", "foreign_balance", "PERSONAL_FIELDS",
           "Allocation"]
