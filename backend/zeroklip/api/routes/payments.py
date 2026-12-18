"""Receipts/refunds (/sales/payments) and supplier payments/refunds (/purchases/payments)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import Model, PositiveMoney, csv_response, pdf_response
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Invalid, NotFound
from zeroklip.models import Allocation, Customer, Payment, Supplier
from zeroklip.services import allocations, payments, pdf

router = APIRouter(tags=["payments"])


class AllocationIn(BaseModel):
    type: str = Field(pattern="^(document|payment)$")
    id: int
    amount: PositiveMoney


class PaymentIn(BaseModel):
    kind: str
    party_id: int
    bank_account_id: int
    pay_date: date
    amount: PositiveMoney
    bank_amount: PositiveMoney | None = None
    reference: str | None = Field(default=None, max_length=60)
    method: str | None = Field(default="EFT", max_length=20)
    notes: str | None = Field(default=None, max_length=2000)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=200)
    post: bool = False


class AllocateIn(BaseModel):
    allocation_date: date
    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)


class ItemRef(BaseModel):
    type: str = Field(pattern="^(document|payment)$")
    id: int


class AllocateItemsIn(BaseModel):
    source: ItemRef
    target: ItemRef
    amount: PositiveMoney
    allocation_date: date


class ReverseIn(BaseModel):
    reversal_date: date
    reason: str = Field(min_length=5, max_length=200)


class PaymentOut(Model):
    id: int
    kind: str
    number: str | None
    status: str
    customer_id: int | None
    supplier_id: int | None
    party_name: str | None = None
    bank_account_id: int
    pay_date: date
    currency_code: str
    amount: Decimal
    bank_amount: Decimal
    reference: str | None
    method: str
    notes: str | None
    allocation_plan: list | None
    gl_transaction_id: int | None
    created_by_id: int | None
    posted_by_id: int | None
    posted_at: datetime | None
    created_at: datetime
    unallocated: Decimal | None = None
    allocations: list[dict] = []


def payment_out(db, payment: Payment, full: bool = True) -> PaymentOut:
    out = PaymentOut.model_validate(payment)
    party = db.get(Customer, payment.customer_id) if payment.customer_id else db.get(Supplier, payment.supplier_id)
    out.party_name = party.name if party else None
    if payment.status == "POSTED":
        out.unallocated = allocations.outstanding(db, payment)
        if full:
            out.allocations = allocations.allocations_of(db, payment)
    return out


def register(module: str, kinds: tuple[str, ...]) -> None:
    base = f"/{module}/payments"

    def load(db, payment_id: int) -> Payment:
        payment = db.get(Payment, payment_id)
        if payment is None or payment.kind not in kinds:
            raise NotFound("Payment not found")
        return payment

    @router.get(base, name=f"{module}_payments")
    def list_payments(ctx: Ctx = Depends(require(f"{module}:read")), kind: str | None = None, status: str | None = None,
                      party_id: int | None = None, q: str | None = Query(default=None, max_length=100),
                      date_from: date | None = None, date_to: date | None = None,
                      limit: int = Query(default=100, le=1000), offset: int = 0,
                      format: str | None = Query(default=None, pattern="^(csv)$")):
        if kind and kind not in kinds:
            raise Invalid("Unknown payment type for this module")
        query = select(Payment).where(Payment.kind.in_((kind,) if kind else kinds))
        if status:
            query = query.where(Payment.status == status)
        if party_id:
            query = query.where((Payment.customer_id == party_id) if module == "sales" else (Payment.supplier_id == party_id))
        if q:
            query = query.where(or_(Payment.number.ilike(f"%{q}%"), Payment.reference.ilike(f"%{q}%")))
        if date_from:
            query = query.where(Payment.pay_date >= date_from)
        if date_to:
            query = query.where(Payment.pay_date <= date_to)
        total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
        rows = ctx.db.execute(query.order_by(Payment.pay_date.desc(), Payment.id.desc())
                              .limit(limit if not format else 100000).offset(offset if not format else 0)).scalars().all()
        items = [payment_out(ctx.db, p, full=False) for p in rows]
        if format == "csv":
            return csv_response(f"{module}-payments.csv", ["type", "number", "status", "date", "party", "reference",
                                                           "currency", "amount", "rand amount", "unallocated"],
                                [[p.kind, p.number, p.status, p.pay_date, p.party_name, p.reference, p.currency_code,
                                  p.amount, p.bank_amount, p.unallocated] for p in items])
        return {"items": items, "total": total}

    @router.get(f"{base}/{{payment_id}}", response_model=PaymentOut, name=f"{module}_payment")
    def get_payment(payment_id: int, ctx: Ctx = Depends(require(f"{module}:read"))):
        return payment_out(ctx.db, load(ctx.db, payment_id))

    @router.post(base, response_model=PaymentOut, status_code=201, name=f"{module}_create_payment")
    def create_payment(body: PaymentIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        if body.kind not in kinds:
            raise Invalid("Unknown payment type for this module")
        payment = payments.save(ctx.db, ctx.actor, body.kind, body)
        if body.post:
            if not ctx.can(f"{module}:post"):
                raise Invalid("You can save this payment as a draft; someone with posting rights must post it")
            payment = payments.post(ctx.db, ctx.actor, payment.id)
        ctx.db.commit()
        return payment_out(ctx.db, payment)

    @router.put(f"{base}/{{payment_id}}", response_model=PaymentOut, name=f"{module}_update_payment")
    def update_payment(payment_id: int, body: PaymentIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        payment = load(ctx.db, payment_id)
        payment = payments.save(ctx.db, ctx.actor, payment.kind, body, payment.id)
        ctx.db.commit()
        return payment_out(ctx.db, payment)

    @router.post(f"{base}/{{payment_id}}/post", response_model=PaymentOut, name=f"{module}_post_payment")
    def post_payment(payment_id: int, ctx: Ctx = Depends(require(f"{module}:post"))):
        payment = payments.post(ctx.db, ctx.actor, load(ctx.db, payment_id).id)
        ctx.db.commit()
        return payment_out(ctx.db, payment)

    @router.post(f"{base}/{{payment_id}}/allocate", response_model=PaymentOut, name=f"{module}_allocate_payment")
    def allocate(payment_id: int, body: AllocateIn, ctx: Ctx = Depends(require(f"{module}:post"))):
        payment = payments.allocate_existing(ctx.db, ctx.actor, load(ctx.db, payment_id).id, body.allocations,
                                             body.allocation_date)
        ctx.db.commit()
        return payment_out(ctx.db, payment)

    @router.post(f"{base}/{{payment_id}}/reverse", response_model=PaymentOut, name=f"{module}_reverse_payment")
    def reverse(payment_id: int, body: ReverseIn, ctx: Ctx = Depends(require(f"{module}:post"))):
        payment = payments.reverse(ctx.db, ctx.actor, load(ctx.db, payment_id).id, body.reversal_date, body.reason)
        ctx.db.commit()
        return payment_out(ctx.db, payment)

    @router.delete(f"{base}/{{payment_id}}", status_code=204, name=f"{module}_delete_payment")
    def delete_payment(payment_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        payments.delete(ctx.db, ctx.actor, load(ctx.db, payment_id).id)
        ctx.db.commit()

    @router.post(f"/{module}/allocations", name=f"{module}_allocate_items")
    def allocate_items(body: AllocateItemsIn, ctx: Ctx = Depends(require(f"{module}:post"))):
        """Allocate a credit note (or any source) to an invoice or refund."""
        source = allocations.load(ctx.db, body.source.type, body.source.id)
        target = allocations.load(ctx.db, body.target.type, body.target.id)
        amount, on = body.amount, body.allocation_date
        expected = "customer" if module == "sales" else "supplier"
        if allocations.party_kind_of(source) != expected:
            raise Invalid("These items belong to the other module")
        allocation = allocations.allocate(ctx.db, ctx.actor, source, target, amount, on)
        ctx.db.commit()
        return {"id": allocation.id, "fx_difference": allocation.fx_difference}

    @router.delete(f"/{module}/allocations/{{allocation_id}}", status_code=204, name=f"{module}_unallocate")
    def unallocate(allocation_id: int, ctx: Ctx = Depends(require(f"{module}:post")), on: date | None = None):
        allocation = ctx.db.get(Allocation, allocation_id)
        if allocation is None:
            raise NotFound("Allocation not found")
        source = allocations.load(ctx.db, "document" if allocation.source_document_id else "payment",
                                  allocation.source_document_id or allocation.source_payment_id)
        if allocations.party_kind_of(source) != ("customer" if module == "sales" else "supplier"):
            raise NotFound("Allocation not found")
        allocations.unallocate(ctx.db, ctx.actor, allocation_id, on or date.today())
        ctx.db.commit()

    if module == "purchases":
        @router.get(f"{base}/{{payment_id}}/remittance", name="purchases_remittance")
        def remittance(payment_id: int, ctx: Ctx = Depends(require("purchases:read"))):
            payment = load(ctx.db, payment_id)
            if payment.kind != "SUPPLIER_PAYMENT" or payment.status != "POSTED":
                raise Invalid("Remittance advices are for posted supplier payments")
            return pdf_response(f"remittance-{payment.number}.pdf", pdf.remittance_pdf(ctx.db, payment))


register("sales", ("RECEIPT", "CUSTOMER_REFUND"))
register("purchases", ("SUPPLIER_PAYMENT", "SUPPLIER_REFUND"))
