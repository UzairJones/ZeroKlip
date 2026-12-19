"""Allocating receipts, payments and credit notes against invoices (open-item accounting).

Customer side: sources (reduce what the customer owes) are RECEIPT payments,
CREDIT_NOTE and WRITE_OFF documents; targets are INVOICE documents and
CUSTOMER_REFUND payments. The supplier side mirrors it.

For foreign-currency items each side carries its rand value at its own rate;
the difference is a realised exchange gain or loss, posted when allocated.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Allocation, Document, Payment
from zeroklip.money import ZERO, money
from zeroklip.services import posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import system_account

SOURCE_DOCS = {"customer": {"CREDIT_NOTE", "WRITE_OFF"}, "supplier": {"SUPPLIER_CREDIT_NOTE"}}
TARGET_DOCS = {"customer": {"INVOICE"}, "supplier": {"SUPPLIER_INVOICE"}}
SOURCE_PAYMENTS = {"customer": {"RECEIPT"}, "supplier": {"SUPPLIER_PAYMENT"}}
TARGET_PAYMENTS = {"customer": {"CUSTOMER_REFUND"}, "supplier": {"SUPPLIER_REFUND"}}


def party_kind_of(obj) -> str:
    return "customer" if obj.customer_id else "supplier"


def party_id_of(obj) -> int:
    return obj.customer_id or obj.supplier_id


def role_of(obj) -> str:
    kind = party_kind_of(obj)
    if isinstance(obj, Document):
        if obj.doc_type in SOURCE_DOCS[kind]:
            return "source"
        if obj.doc_type in TARGET_DOCS[kind]:
            return "target"
    else:
        if obj.kind in SOURCE_PAYMENTS[kind]:
            return "source"
        if obj.kind in TARGET_PAYMENTS[kind]:
            return "target"
    raise Invalid("This item cannot be allocated")


def _allocations_for(db: Session, obj) -> list[Allocation]:
    if isinstance(obj, Document):
        cond = or_(Allocation.source_document_id == obj.id, Allocation.target_document_id == obj.id)
    else:
        cond = or_(Allocation.source_payment_id == obj.id, Allocation.target_payment_id == obj.id)
    return db.execute(select(Allocation).where(cond)).scalars().all()


def allocated(db: Session, obj, as_at: date | None = None) -> Decimal:
    total = ZERO
    for allocation in _allocations_for(db, obj):
        if as_at is None or allocation.allocation_date <= as_at:
            total += allocation.amount
    return total


def amount_of(obj) -> Decimal:
    return obj.total if isinstance(obj, Document) else obj.amount


def base_of(obj) -> Decimal:
    return obj.base_total if isinstance(obj, Document) else obj.bank_amount


def rate_of(obj) -> Decimal:
    if isinstance(obj, Document):
        return obj.exchange_rate
    return obj.bank_amount / obj.amount if obj.amount else Decimal(1)


def outstanding(db: Session, obj, as_at: date | None = None) -> Decimal:
    return amount_of(obj) - allocated(db, obj, as_at)


def base_used(db: Session, obj) -> Decimal:
    total = ZERO
    for allocation in _allocations_for(db, obj):
        is_source = allocation.source_document_id == obj.id if isinstance(obj, Document) else \
            allocation.source_payment_id == obj.id
        total += allocation.source_base if is_source else allocation.target_base
    return total


def base_outstanding(db: Session, obj) -> Decimal:
    return base_of(obj) - base_used(db, obj)


def _is_open(obj) -> bool:
    return obj.status == "POSTED"


def open_items(db: Session, kind: str, party_id: int, include_settled: bool = False) -> list[dict]:
    """Posted documents and payments for a party with what is still open on each.

    sign: +1 increases the balance (invoices, refunds), -1 reduces it.
    """
    items = []
    party_col = Document.customer_id if kind == "customer" else Document.supplier_id
    doc_types = SOURCE_DOCS[kind] | TARGET_DOCS[kind]
    for doc in db.execute(select(Document).where(party_col == party_id, Document.status == "POSTED",
                                                 Document.doc_type.in_(doc_types))
                          .order_by(Document.doc_date, Document.id)).scalars():
        left = outstanding(db, doc)
        if left == 0 and not include_settled:
            continue
        items.append({
            "type": "document", "id": doc.id, "doc_type": doc.doc_type, "number": doc.number,
            "reference": doc.reference, "date": doc.doc_date, "due_date": doc.due_date,
            "currency_code": doc.currency_code, "total": doc.total, "outstanding": left,
            "base_outstanding": base_outstanding(db, doc),
            "sign": 1 if doc.doc_type in TARGET_DOCS[kind] else -1,
        })
    pay_col = Payment.customer_id if kind == "customer" else Payment.supplier_id
    kinds = SOURCE_PAYMENTS[kind] | TARGET_PAYMENTS[kind]
    for payment in db.execute(select(Payment).where(pay_col == party_id, Payment.status == "POSTED",
                                                    Payment.kind.in_(kinds))
                              .order_by(Payment.pay_date, Payment.id)).scalars():
        left = outstanding(db, payment)
        if left == 0 and not include_settled:
            continue
        items.append({
            "type": "payment", "id": payment.id, "doc_type": payment.kind, "number": payment.number,
            "reference": payment.reference, "date": payment.pay_date, "due_date": None,
            "currency_code": payment.currency_code, "total": payment.amount, "outstanding": left,
            "base_outstanding": base_outstanding(db, payment),
            "sign": 1 if payment.kind in TARGET_PAYMENTS[kind] else -1,
        })
    items.sort(key=lambda i: (i["date"], i["id"]))
    return items


def load(db: Session, item_type: str, item_id: int):
    model = Document if item_type == "document" else Payment
    obj = db.get(model, item_id)
    if obj is None:
        raise NotFound(f"{item_type.capitalize()} {item_id} not found")
    return obj


def allocate(db: Session, actor: Actor, source, target, amount: Decimal, on: date) -> Allocation:
    amount = money(amount)
    if amount <= 0:
        raise Invalid("Allocate a positive amount")
    from zeroklip.services import periods

    # An allocation decides what was owed on its date, so it can't go into a locked month or closed year
    periods.assert_postable(db, on)
    if role_of(source) != "source" or role_of(target) != "target":
        raise Invalid("Allocate a receipt, payment or credit note against an invoice or refund")
    if not (_is_open(source) and _is_open(target)):
        raise Conflict("Both items must be posted (and not reversed)")
    kind = party_kind_of(source)
    if party_kind_of(target) != kind or party_id_of(source) != party_id_of(target):
        raise Invalid("Both items must belong to the same customer or supplier")
    if source.currency_code != target.currency_code:
        raise Invalid("Both items must be in the same currency")
    source_left = outstanding(db, source)
    target_left = outstanding(db, target)
    if amount > source_left:
        raise Invalid(f"Only {source_left} is left to allocate on {source.number}")
    if amount > target_left:
        raise Invalid(f"Only {target_left} is outstanding on {target.number}")
    source_base = base_outstanding(db, source) if amount == source_left else money(amount * rate_of(source))
    target_base = base_outstanding(db, target) if amount == target_left else money(amount * rate_of(target))
    allocation = Allocation(
        allocation_date=on, amount=amount, source_base=source_base, target_base=target_base,
        created_by_id=actor.user_id,
        source_document_id=source.id if isinstance(source, Document) else None,
        source_payment_id=source.id if isinstance(source, Payment) else None,
        target_document_id=target.id if isinstance(target, Document) else None,
        target_payment_id=target.id if isinstance(target, Payment) else None,
    )
    # Residual left on the control account by this pair, in rand.
    residual = target_base - source_base
    if residual != 0:
        draft = posting.Draft()
        fx = system_account(db, "FX_REALISED").id
        if kind == "customer":
            control = system_account(db, "AR_CONTROL").id
            party = {"customer_id": party_id_of(source)}
            draft.credit(control, residual, **party, currency_code=source.currency_code, foreign_amount=ZERO)
            draft.debit(fx, residual, description="Realised exchange difference")
        else:
            control = system_account(db, "AP_CONTROL").id
            party = {"supplier_id": party_id_of(source)}
            draft.debit(control, residual, **party, currency_code=source.currency_code, foreign_amount=ZERO)
            draft.credit(fx, residual, description="Realised exchange difference")
        txn = posting.post(
            db, actor, txn_date=on, source_type="fx_realised", source_id=None,
            description=f"Exchange difference: {source.number} against {target.number}",
            lines=draft.lines, reference=target.number,
        )
        allocation.fx_difference = residual if kind == "supplier" else -residual
        allocation.fx_gl_transaction_id = txn.id
    db.add(allocation)
    db.flush()
    record(db, actor, "allocate", "allocation", allocation.id,
           f"Allocated {amount} {source.currency_code} of {source.number} to {target.number}",
           {"fx_difference": allocation.fx_difference})
    return allocation


def unallocate(db: Session, actor: Actor, allocation_id: int, on: date) -> None:
    allocation = db.get(Allocation, allocation_id)
    if allocation is None:
        raise NotFound("Allocation not found")
    from zeroklip.services import periods

    period = periods.period_for(db, allocation.allocation_date)
    if period is not None and (period.is_locked or period.fiscal_year.is_closed):
        raise Conflict(f"This allocation is dated {allocation.allocation_date.isoformat()}, in a locked period; "
                       "unlock the period first")
    if allocation.fx_gl_transaction_id:
        posting.reverse(db, actor, allocation.fx_gl_transaction_id, reversal_date=max(on, allocation.allocation_date),
                        description="Reversal of exchange difference (allocation removed)")
    record(db, actor, "unallocate", "allocation", allocation.id, f"Removed allocation of {allocation.amount}")
    db.delete(allocation)
    db.flush()


def allocations_of(db: Session, obj) -> list[dict]:
    result = []
    for allocation in _allocations_for(db, obj):
        is_source = (allocation.source_document_id == obj.id) if isinstance(obj, Document) else \
            (allocation.source_payment_id == obj.id)
        if is_source:
            other = load(db, "document" if allocation.target_document_id else "payment",
                         allocation.target_document_id or allocation.target_payment_id)
        else:
            other = load(db, "document" if allocation.source_document_id else "payment",
                         allocation.source_document_id or allocation.source_payment_id)
        result.append({
            "id": allocation.id, "date": allocation.allocation_date, "amount": allocation.amount,
            "other_type": "document" if isinstance(other, Document) else "payment", "other_id": other.id,
            "other_number": other.number,
            "other_kind": other.doc_type if isinstance(other, Document) else other.kind,
            "fx_difference": allocation.fx_difference,
        })
    return result


def total_allocated_query(db: Session):  # pragma: no cover - helper for reports
    return select(func.sum(Allocation.amount))
