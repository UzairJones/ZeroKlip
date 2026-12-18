"""Recurring invoices (subscriptions, retainers): a template generates invoices on schedule."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Customer, Document, DocumentLine, RecurringInvoice
from zeroklip.money import ZERO, money
from zeroklip.services import documents
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company
from zeroklip.services.loans import add_months

STEPS = {"WEEKLY": None, "MONTHLY": 1, "QUARTERLY": 3, "ANNUALLY": 12}


def advance(day: date, frequency: str) -> date:
    if frequency == "WEEKLY":
        return day + timedelta(days=7)
    return add_months(day, STEPS[frequency])


def save(db: Session, actor: Actor, data, recurring_id: int | None = None) -> RecurringInvoice:
    if data.frequency not in STEPS:
        raise Invalid("Frequency must be WEEKLY, MONTHLY, QUARTERLY or ANNUALLY")
    if data.auto_post and get_company(db).segregation_of_duties:
        raise Invalid("Automatic posting is not allowed while segregation of duties is on")
    template = documents.save(db, actor, "INVOICE", data.template,
                              None if recurring_id is None else db.get(RecurringInvoice, recurring_id).template_document_id)
    template.status = "TEMPLATE"
    if recurring_id is None:
        recurring = RecurringInvoice(template_document_id=template.id, created_by_id=actor.user_id, name=data.name,
                                     frequency=data.frequency, next_run_date=data.next_run_date,
                                     end_date=data.end_date, auto_post=data.auto_post, is_active=data.is_active)
        db.add(recurring)
    else:
        recurring = db.get(RecurringInvoice, recurring_id)
        if recurring is None:
            raise NotFound("Recurring invoice not found")
        for key in ("name", "frequency", "next_run_date", "end_date", "auto_post", "is_active"):
            setattr(recurring, key, getattr(data, key))
    db.flush()
    record(db, actor, "save", "recurring_invoice", recurring.id, f"Saved recurring invoice {recurring.name}")
    return recurring


def generate_one(db: Session, actor: Actor, recurring: RecurringInvoice, invoice_date: date) -> Document:
    template = db.get(Document, recurring.template_document_id)
    customer = db.get(Customer, template.customer_id)
    if customer is None or not customer.is_active:
        raise Conflict(f"{recurring.name}: the customer is inactive")
    invoice = Document(
        doc_type="INVOICE", status="DRAFT", customer_id=template.customer_id, doc_date=invoice_date,
        due_date=invoice_date + timedelta(days=customer.payment_terms_days or 30), reference=template.reference,
        currency_code=template.currency_code, exchange_rate=template.exchange_rate,
        tax_inclusive=template.tax_inclusive, party_name=customer.name, party_address=documents.address_block(customer),
        party_vat_number=customer.vat_number, subtotal=template.subtotal, tax_total=template.tax_total,
        total=template.total, base_subtotal=template.base_subtotal, base_tax=template.base_tax,
        base_total=template.base_total, notes=template.notes, terms=template.terms, created_by_id=recurring.created_by_id,
    )
    if template.currency_code != "ZAR":
        rate = documents.default_rate(db, template.currency_code, invoice_date)
        if rate:
            invoice.exchange_rate = rate
    for line in template.lines:
        invoice.lines.append(DocumentLine(
            line_no=line.line_no, item_id=line.item_id, description=line.description, quantity=line.quantity,
            unit_price=line.unit_price, discount_percent=line.discount_percent, tax_code_id=line.tax_code_id,
            account_id=line.account_id, cost_centre_id=line.cost_centre_id, subtotal=line.subtotal,
            tax_amount=line.tax_amount, total=line.total,
            base_subtotal=money(line.subtotal * invoice.exchange_rate),
            base_tax=money(line.tax_amount * invoice.exchange_rate),
        ))
    invoice.base_subtotal = sum((l.base_subtotal for l in invoice.lines), ZERO)
    invoice.base_tax = sum((l.base_tax for l in invoice.lines), ZERO)
    invoice.base_total = invoice.base_subtotal + invoice.base_tax
    db.add(invoice)
    db.flush()
    if recurring.auto_post:
        documents.post(db, actor, invoice.id)
    return invoice


def run_due(db: Session, actor: Actor, today: date | None = None) -> list[int]:
    today = today or date.today()
    created = []
    for recurring in db.execute(select(RecurringInvoice).where(RecurringInvoice.is_active.is_(True),
                                                               RecurringInvoice.next_run_date <= today)).scalars().all():
        while recurring.next_run_date <= today and (recurring.end_date is None or recurring.next_run_date <= recurring.end_date):
            invoice = generate_one(db, actor, recurring, recurring.next_run_date)
            created.append(invoice.id)
            recurring.next_run_date = advance(recurring.next_run_date, recurring.frequency)
        if recurring.end_date and recurring.next_run_date > recurring.end_date:
            recurring.is_active = False
        recurring.last_run_at = utcnow()
    if created:
        record(db, actor, "generate", "recurring_invoice", None, f"Generated {len(created)} recurring invoice(s)",
               {"documents": created})
    return created
