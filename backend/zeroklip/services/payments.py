"""Customer receipts and refunds; supplier payments and refunds.

A payment can be saved as a draft (e.g. a supplier payment waiting for
approval) with an allocation plan, and is applied to invoices when posted.
  RECEIPT           Dr bank   Cr customer control
  CUSTOMER_REFUND   Dr customer control   Cr bank
  SUPPLIER_PAYMENT  Dr supplier control   Cr bank
  SUPPLIER_REFUND   Dr bank   Cr supplier control
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import Allocation, BankAccount, Customer, Payment, Supplier
from zeroklip.models.documents import PAYMENT_KINDS
from zeroklip.money import money
from zeroklip.services import allocations, numbering, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company, system_account

CUSTOMER_KINDS = {"RECEIPT", "CUSTOMER_REFUND"}
LABELS = {"RECEIPT": "Receipt", "CUSTOMER_REFUND": "Customer refund", "SUPPLIER_PAYMENT": "Supplier payment",
          "SUPPLIER_REFUND": "Supplier refund"}
MONEY_IN = {"RECEIPT", "SUPPLIER_REFUND"}


def save(db: Session, actor: Actor, kind: str, data, payment_id: int | None = None) -> Payment:
    if kind not in PAYMENT_KINDS:
        raise Invalid("Unknown payment type")
    if payment_id is None:
        payment = Payment(kind=kind, status="DRAFT", created_by_id=actor.user_id)
    else:
        payment = db.get(Payment, payment_id)
        if payment is None or payment.kind != kind:
            raise NotFound("Payment not found")
        if payment.status != "DRAFT":
            raise Conflict("Posted payments cannot be changed; reverse them instead")
        payment.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it
    customer = kind in CUSTOMER_KINDS
    party = db.get(Customer if customer else Supplier, data.party_id)
    if party is None or not party.is_active:
        raise Invalid(f"Choose an active {'customer' if customer else 'supplier'}")
    bank = db.get(BankAccount, data.bank_account_id)
    if bank is None or not bank.is_active:
        raise Invalid("Choose an active bank account")
    payment.customer_id = party.id if customer else None
    payment.supplier_id = None if customer else party.id
    payment.bank_account_id = bank.id
    payment.pay_date = data.pay_date
    payment.currency_code = party.currency_code
    payment.amount = money(data.amount)
    if payment.amount <= 0:
        raise Invalid("The amount must be more than zero")
    if party.currency_code == "ZAR":
        payment.bank_amount = payment.amount
    else:
        if not data.bank_amount or data.bank_amount <= 0:
            raise Invalid(f"Enter the rand amount that went through the bank for this {party.currency_code} payment")
        payment.bank_amount = money(data.bank_amount)
    payment.reference = data.reference
    payment.method = data.method or "EFT"
    payment.notes = data.notes
    plan = []
    for entry in data.allocations or []:
        if entry.amount and entry.amount > 0:
            plan.append({"type": entry.type, "id": entry.id, "amount": str(money(entry.amount))})
    planned = sum((Decimal(p["amount"]) for p in plan), Decimal(0))
    if planned > payment.amount:
        raise Invalid(f"Allocations ({planned}) are more than the payment ({payment.amount})")
    payment.allocation_plan = plan
    if payment.id is None:
        db.add(payment)
    db.flush()
    record(db, actor, "save", "payment", payment.id, f"Saved draft {LABELS[kind].lower()} of {payment.amount}",
           {"currency": payment.currency_code})
    return payment


def post(db: Session, actor: Actor, payment_id: int) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    if payment.status != "DRAFT":
        raise Conflict("This payment is already posted")
    company = get_company(db)
    if company.segregation_of_duties and payment.created_by_id == actor.user_id:
        raise Forbidden("Segregation of duties is on: another user must approve and post this payment")
    payment.number = numbering.next_number(db, payment.kind)
    bank = db.get(BankAccount, payment.bank_account_id)
    customer = payment.kind in CUSTOMER_KINDS
    control = system_account(db, "AR_CONTROL" if customer else "AP_CONTROL").id
    party = {"customer_id": payment.customer_id} if customer else {"supplier_id": payment.supplier_id}
    draft = posting.Draft()
    label = f"{LABELS[payment.kind]} {payment.number}"
    if payment.kind in MONEY_IN:
        draft.debit(bank.account_id, payment.bank_amount, description=label)
        draft.credit(control, payment.bank_amount, description=label, currency_code=payment.currency_code,
                     foreign_amount=-payment.amount, **party)
    else:
        draft.debit(control, payment.bank_amount, description=label, currency_code=payment.currency_code,
                    foreign_amount=payment.amount, **party)
        draft.credit(bank.account_id, payment.bank_amount, description=label)
    txn = posting.post(db, actor, txn_date=payment.pay_date, source_type=payment.kind.lower(),
                       source_id=payment.id, description=label, lines=draft.lines, reference=payment.number)
    payment.status = "POSTED"
    payment.gl_transaction_id = txn.id
    payment.posted_by_id = actor.user_id
    payment.posted_at = utcnow()
    db.flush()
    for entry in payment.allocation_plan or []:
        other = allocations.load(db, entry["type"], int(entry["id"]))
        if allocations.role_of(payment) == "source":
            allocations.allocate(db, actor, payment, other, Decimal(entry["amount"]), payment.pay_date)
        else:
            allocations.allocate(db, actor, other, payment, Decimal(entry["amount"]), payment.pay_date)
    record(db, actor, "post", "payment", payment.id, f"Posted {label} for {payment.amount} {payment.currency_code}")
    return payment


def allocate_existing(db: Session, actor: Actor, payment_id: int, entries, on: date) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None or payment.status != "POSTED":
        raise NotFound("Posted payment not found")
    for entry in entries:
        other = allocations.load(db, entry.type, entry.id)
        if allocations.role_of(payment) == "source":
            allocations.allocate(db, actor, payment, other, entry.amount, on)
        else:
            allocations.allocate(db, actor, other, payment, entry.amount, on)
    return payment


def reverse(db: Session, actor: Actor, payment_id: int, on: date, reason: str) -> Payment:
    """For a bounced/returned payment or a capture error: unallocate, then post the mirror entry."""
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    if payment.status != "POSTED":
        raise Conflict("Only posted payments can be reversed")
    for allocation in list(db.execute(select(Allocation).where(
            (Allocation.source_payment_id == payment.id) | (Allocation.target_payment_id == payment.id))).scalars()):
        allocations.unallocate(db, actor, allocation.id, on)
    txn = posting.reverse(db, actor, payment.gl_transaction_id, reversal_date=on,
                          description=f"Reversal of {LABELS[payment.kind].lower()} {payment.number}: {reason}"[:300])
    payment.status = "REVERSED"
    payment.reversal_gl_transaction_id = txn.id
    record(db, actor, "reverse", "payment", payment.id, f"Reversed {payment.number}", {"reason": reason})
    return payment


def delete(db: Session, actor: Actor, payment_id: int) -> None:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    if payment.status != "DRAFT":
        raise Conflict("Posted payments cannot be deleted; reverse them instead")
    record(db, actor, "delete", "payment", payment.id, f"Deleted draft {LABELS[payment.kind].lower()}")
    db.delete(payment)
