"""Sales and purchase documents, mounted separately so each has its own permissions:
/sales/documents (quotes, invoices, credit notes, write-offs) and
/purchases/documents (purchase orders, supplier invoices, supplier credit notes).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import LongText, Model, PercentIn, PriceIn, QuantityIn, RateIn, csv_response, pdf_response
from zeroklip.api.deps import Ctx, require
from zeroklip.db.types import utcnow
from zeroklip.errors import Invalid, NotFound
from zeroklip.models import Attachment, Document, RecurringInvoice
from zeroklip.models.documents import PURCHASE_TYPES, SALES_TYPES
from zeroklip.money import ZERO, money
from zeroklip.services import allocations, documents, mailer, pdf, recurring
from zeroklip.services.audit import record
from zeroklip.services.company import get_company

router = APIRouter(tags=["documents"])


class LineIn(BaseModel):
    item_id: int | None = None
    description: str | None = Field(default=None, max_length=500)
    quantity: QuantityIn = Decimal(1)
    unit_price: PriceIn = Decimal(0)
    discount_percent: PercentIn = Decimal(0)
    tax_code_id: int | None = None
    account_id: int | None = None
    cost_centre_id: int | None = None


class DocumentIn(BaseModel):
    doc_type: str
    party_id: int
    doc_date: date
    due_date: date | None = None
    reference: str | None = Field(default=None, max_length=60)
    exchange_rate: RateIn | None = None
    tax_inclusive: bool = False
    notes: LongText | None = None
    terms: LongText | None = None
    reason: str | None = Field(default=None, max_length=300)
    valid_tax_invoice: bool = True
    is_opening_balance: bool = False
    related_document_id: int | None = None
    lines: list[LineIn] = Field(min_length=1, max_length=300)


class LineOut(Model):
    id: int
    line_no: int
    item_id: int | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    discount_percent: Decimal
    tax_code_id: int | None
    account_id: int | None
    cost_centre_id: int | None
    subtotal: Decimal
    tax_amount: Decimal
    total: Decimal


class DocumentOut(Model):
    id: int
    doc_type: str
    number: str | None
    status: str
    customer_id: int | None
    supplier_id: int | None
    party_name: str | None
    party_address: str | None
    party_vat_number: str | None
    doc_date: date
    due_date: date | None
    reference: str | None
    currency_code: str
    exchange_rate: Decimal
    tax_inclusive: bool
    subtotal: Decimal
    tax_total: Decimal
    total: Decimal
    base_total: Decimal
    notes: str | None
    terms: str | None
    reason: str | None
    related_document_id: int | None
    valid_tax_invoice: bool
    is_opening_balance: bool
    gl_transaction_id: int | None
    created_by_id: int | None
    posted_by_id: int | None
    posted_at: datetime | None
    emailed_at: datetime | None
    created_at: datetime
    outstanding: Decimal | None = None
    payment_status: str | None = None
    lines: list[LineOut] = []
    allocations: list[dict] = []
    attachments: int = 0


class StatusIn(BaseModel):
    status: str


class EmailIn(BaseModel):
    to: str = Field(min_length=3, max_length=500)
    subject: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=5000)


class WriteOffIn(BaseModel):
    write_off_date: date
    reason: str = Field(min_length=5, max_length=300)


class RecurringIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    frequency: str = "MONTHLY"
    next_run_date: date
    end_date: date | None = None
    auto_post: bool = False
    is_active: bool = True
    template: DocumentIn


def doc_out(db, doc: Document, full: bool = True) -> DocumentOut:
    out = DocumentOut.model_validate({**{k: getattr(doc, k) for k in DocumentOut.model_fields
                                         if k not in ("lines", "allocations", "attachments", "outstanding",
                                                      "payment_status")}, "lines": []})
    if doc.status == "POSTED" and doc.doc_type in ("INVOICE", "CREDIT_NOTE", "WRITE_OFF", "SUPPLIER_INVOICE",
                                                   "SUPPLIER_CREDIT_NOTE"):
        left = allocations.outstanding(db, doc)
        out.outstanding = left
        if doc.doc_type in ("INVOICE", "SUPPLIER_INVOICE"):
            if left == 0:
                out.payment_status = "PAID"
            elif left < doc.total:
                out.payment_status = "PARTLY_PAID"
            elif doc.due_date and doc.due_date < date.today():
                out.payment_status = "OVERDUE"
            else:
                out.payment_status = "UNPAID"
        else:
            out.payment_status = "ALLOCATED" if left == 0 else "UNALLOCATED"
    if full:
        out.lines = [LineOut.model_validate(line) for line in doc.lines]
        if doc.status == "POSTED":
            out.allocations = allocations.allocations_of(db, doc)
        out.attachments = db.execute(select(func.count()).select_from(Attachment).where(
            Attachment.entity_type == "document", Attachment.entity_id == doc.id)).scalar_one()
    return out


def register(module: str, types: tuple[str, ...]) -> None:
    base = f"/{module}/documents"

    def load(db, doc_id: int) -> Document:
        doc = db.get(Document, doc_id)
        if doc is None or doc.doc_type not in types:
            raise NotFound("Document not found")
        return doc

    @router.get(base, name=f"{module}_documents")
    def list_documents(ctx: Ctx = Depends(require(f"{module}:read")), doc_type: str | None = None,
                       status: str | None = None, party_id: int | None = None,
                       q: str | None = Query(default=None, max_length=100), date_from: date | None = None,
                       date_to: date | None = None, unpaid: bool = False, limit: int = Query(default=100, le=1000),
                       offset: int = 0, format: str | None = Query(default=None, pattern="^(csv)$")):
        query = select(Document).where(Document.doc_type.in_((doc_type,) if doc_type else types),
                                       Document.status != "TEMPLATE")
        if doc_type and doc_type not in types:
            raise Invalid("Unknown document type for this module")
        if status:
            query = query.where(Document.status == status)
        if party_id:
            query = query.where((Document.customer_id == party_id) if module == "sales" else (Document.supplier_id == party_id))
        if q:
            like = f"%{q}%"
            query = query.where(or_(Document.number.ilike(like), Document.reference.ilike(like),
                                    Document.party_name.ilike(like)))
        if date_from:
            query = query.where(Document.doc_date >= date_from)
        if date_to:
            query = query.where(Document.doc_date <= date_to)
        query = query.order_by(Document.doc_date.desc(), Document.id.desc())
        if unpaid:
            docs = [d for d in ctx.db.execute(query.where(Document.status == "POSTED")).scalars()
                    if allocations.outstanding(ctx.db, d) != 0]
            total = len(docs)
            docs = docs[offset:offset + limit]
        else:
            total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
            docs = ctx.db.execute(query.limit(limit if not format else 100000).offset(offset if not format else 0)).scalars().all()
        items = [doc_out(ctx.db, d, full=False) for d in docs]
        if format == "csv":
            return csv_response(f"{module}-documents.csv",
                                ["type", "number", "status", "date", "due", "party", "reference", "currency",
                                 "excl", "vat", "total", "outstanding"],
                                [[d.doc_type, d.number, d.status, d.doc_date, d.due_date, d.party_name, d.reference,
                                  d.currency_code, d.subtotal, d.tax_total, d.total, d.outstanding] for d in items])
        return {"items": items, "total": total}

    @router.get(f"{base}/{{doc_id}}", response_model=DocumentOut, name=f"{module}_document")
    def get_document(doc_id: int, ctx: Ctx = Depends(require(f"{module}:read"))):
        return doc_out(ctx.db, load(ctx.db, doc_id))

    @router.post(base, response_model=DocumentOut, status_code=201, name=f"{module}_create_document")
    def create_document(body: DocumentIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        if body.doc_type not in types:
            raise Invalid("Unknown document type for this module")
        doc = documents.save(ctx.db, ctx.actor, body.doc_type, body)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.put(f"{base}/{{doc_id}}", response_model=DocumentOut, name=f"{module}_update_document")
    def update_document(doc_id: int, body: DocumentIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = load(ctx.db, doc_id)
        if body.doc_type != doc.doc_type:
            raise Invalid("The document type cannot change")
        doc = documents.save(ctx.db, ctx.actor, doc.doc_type, body, doc.id)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.post(f"{base}/{{doc_id}}/post", response_model=DocumentOut, name=f"{module}_post_document")
    def post_document(doc_id: int, ctx: Ctx = Depends(require(f"{module}:post"))):
        doc = documents.post(ctx.db, ctx.actor, load(ctx.db, doc_id).id)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.post(f"{base}/{{doc_id}}/convert", response_model=DocumentOut, name=f"{module}_convert_document")
    def convert(doc_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = documents.convert(ctx.db, ctx.actor, load(ctx.db, doc_id).id)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.post(f"{base}/{{doc_id}}/duplicate", response_model=DocumentOut, name=f"{module}_duplicate_document")
    def duplicate(doc_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = documents.duplicate(ctx.db, ctx.actor, load(ctx.db, doc_id).id)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.post(f"{base}/{{doc_id}}/credit-note", response_model=DocumentOut, name=f"{module}_credit_note")
    def credit_note(doc_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = documents.credit_note_for(ctx.db, ctx.actor, load(ctx.db, doc_id).id)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.post(f"{base}/{{doc_id}}/status", response_model=DocumentOut, name=f"{module}_document_status")
    def set_status(doc_id: int, body: StatusIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = documents.set_status(ctx.db, ctx.actor, load(ctx.db, doc_id).id, body.status)
        ctx.db.commit()
        return doc_out(ctx.db, doc)

    @router.delete(f"{base}/{{doc_id}}", status_code=204, name=f"{module}_delete_document")
    def delete_document(doc_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        documents.delete(ctx.db, ctx.actor, load(ctx.db, doc_id).id)
        ctx.db.commit()

    @router.get(f"{base}/{{doc_id}}/pdf", name=f"{module}_document_pdf")
    def document_pdf(doc_id: int, ctx: Ctx = Depends(require(f"{module}:read"))):
        doc = load(ctx.db, doc_id)
        name = f"{(doc.number or 'draft-' + str(doc.id)).lower()}.pdf"
        return pdf_response(name, pdf.document_pdf(ctx.db, doc))

    @router.post(f"{base}/{{doc_id}}/email", name=f"{module}_email_document")
    def email_document(doc_id: int, body: EmailIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        doc = load(ctx.db, doc_id)
        if doc.doc_type in ("INVOICE", "CREDIT_NOTE") and doc.status != "POSTED":
            raise Invalid("Post the document before sending it")
        company = get_company(ctx.db)
        label = documents.LABELS[doc.doc_type]
        name = company.trading_name or company.legal_name
        mailer.send(company, body.to, body.subject or f"{label} {doc.number} from {name}",
                    body.message or f"Please find {label.lower()} {doc.number} attached.\n\nKind regards\n{name}",
                    [(f"{(doc.number or 'document').lower()}.pdf", pdf.document_pdf(ctx.db, doc), "application/pdf")])
        doc.emailed_at = utcnow()
        record(ctx.db, ctx.actor, "email", "document", doc.id, f"Emailed {doc.number}")
        ctx.db.commit()
        return {"sent": True}

    if module == "sales":
        @router.post(f"{base}/{{doc_id}}/write-off", response_model=DocumentOut, name="sales_write_off")
        def write_off(doc_id: int, body: WriteOffIn, ctx: Ctx = Depends(require("sales:post"))):
            from types import SimpleNamespace

            invoice = load(ctx.db, doc_id)
            if invoice.doc_type != "INVOICE" or invoice.status != "POSTED":
                raise Invalid("Only posted invoices can be written off")
            left = allocations.outstanding(ctx.db, invoice)
            if left <= 0:
                raise Invalid("Nothing is outstanding on this invoice")
            ratio = left / invoice.total
            lines = [SimpleNamespace(item_id=None, description=f"Bad debt: {line.description}"[:500],
                                     quantity=Decimal(1),
                                     unit_price=money(line.total * ratio),
                                     discount_percent=ZERO, tax_code_id=line.tax_code_id, account_id=None,
                                     cost_centre_id=line.cost_centre_id) for line in invoice.lines]
            # Lines are VAT-inclusive slices of what is still owed; fix rounding on the last line.
            allotted = sum((l.unit_price for l in lines), ZERO)
            lines[-1].unit_price += left - allotted
            data = SimpleNamespace(party_id=invoice.customer_id, doc_date=body.write_off_date, due_date=None,
                                   reference=invoice.number, exchange_rate=invoice.exchange_rate, tax_inclusive=True,
                                   notes=None, terms=None, reason=body.reason, valid_tax_invoice=True,
                                   is_opening_balance=False, related_document_id=invoice.id, lines=lines)
            doc = documents.save(ctx.db, ctx.actor, "WRITE_OFF", data)
            doc = documents.post(ctx.db, ctx.actor, doc.id)
            ctx.db.commit()
            return doc_out(ctx.db, doc)


register("sales", SALES_TYPES)
register("purchases", PURCHASE_TYPES)


# ---------------------------------------------------------------- recurring invoices


class RecurringOut(Model):
    id: int
    name: str
    template_document_id: int
    frequency: str
    next_run_date: date
    end_date: date | None
    auto_post: bool
    is_active: bool
    last_run_at: datetime | None
    template: DocumentOut | None = None


@router.get("/sales/recurring", response_model=list[RecurringOut])
def list_recurring(ctx: Ctx = Depends(require("sales:read"))):
    result = []
    for item in ctx.db.execute(select(RecurringInvoice).order_by(RecurringInvoice.next_run_date)).scalars():
        out = RecurringOut.model_validate(item)
        out.template = doc_out(ctx.db, ctx.db.get(Document, item.template_document_id))
        result.append(out)
    return result


@router.post("/sales/recurring", response_model=RecurringOut, status_code=201)
def create_recurring(body: RecurringIn, ctx: Ctx = Depends(require("sales:write"))):
    body.template.doc_type = "INVOICE"
    item = recurring.save(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return RecurringOut.model_validate(item)


@router.put("/sales/recurring/{recurring_id}", response_model=RecurringOut)
def update_recurring(recurring_id: int, body: RecurringIn, ctx: Ctx = Depends(require("sales:write"))):
    if ctx.db.get(RecurringInvoice, recurring_id) is None:
        raise NotFound("Recurring invoice not found")
    body.template.doc_type = "INVOICE"
    item = recurring.save(ctx.db, ctx.actor, body, recurring_id)
    ctx.db.commit()
    return RecurringOut.model_validate(item)


@router.post("/sales/recurring/run")
def run_recurring(ctx: Ctx = Depends(require("sales:write"))):
    created = recurring.run_due(ctx.db, ctx.actor)
    ctx.db.commit()
    return {"created": created}
