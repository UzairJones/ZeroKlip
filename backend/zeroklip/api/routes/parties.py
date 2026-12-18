"""Customers (debtors) and suppliers (creditors).

No `from __future__ import annotations` here: the routes are built in a function and
FastAPI must see the real schema classes, not unresolvable strings.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import Code, LongText, Model, MoneyIn, Name, csv_response, pdf_response
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import NotFound
from zeroklip.models import Customer, GLLine, Supplier
from zeroklip.money import ZERO
from zeroklip.security.crypto import mask
from zeroklip.services import allocations, mailer, parties, pdf, reports
from zeroklip.services.audit import record
from zeroklip.services.company import get_company, system_account

router = APIRouter(tags=["parties"])


class PartyBase(BaseModel):
    code: Code | None = None
    name: Name
    contact_person: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    vat_number: str | None = Field(default=None, max_length=20)
    registration_number: str | None = Field(default=None, max_length=30)
    address: LongText | None = None
    city: str | None = Field(default=None, max_length=80)
    postal_code: str | None = Field(default=None, max_length=10)
    country: str = Field(default="South Africa", max_length=60)
    currency_code: str = Field(default="ZAR", min_length=3, max_length=3)
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    default_tax_code_id: int | None = None
    is_active: bool = True
    notes: LongText | None = None


class CustomerIn(PartyBase):
    credit_limit: MoneyIn | None = None


class SupplierIn(PartyBase):
    default_account_id: int | None = None
    bank_name: str | None = Field(default=None, max_length=60)
    branch_code: str | None = Field(default=None, max_length=10)
    bank_account_number: str | None = Field(default=None, max_length=40)
    bank_account_type: str | None = Field(default=None, max_length=20)


def _partial(model):
    """Same fields and constraints, all optional (for PATCH)."""
    from typing import Annotated, Optional

    from pydantic import create_model

    fields = {}
    for name, field in model.model_fields.items():
        inner = Annotated[(field.annotation, *field.metadata)] if field.metadata else field.annotation
        fields[name] = (Optional[inner], None)
    return create_model(f"{model.__name__}Update", **fields)


CustomerUpdate = _partial(CustomerIn)
SupplierUpdate = _partial(SupplierIn)


class PartyOut(Model):
    id: int
    code: str
    name: str
    contact_person: str | None
    email: str | None
    phone: str | None
    vat_number: str | None
    registration_number: str | None
    address: str | None
    city: str | None
    postal_code: str | None
    country: str
    currency_code: str
    payment_terms_days: int
    default_tax_code_id: int | None
    is_active: bool
    notes: str | None
    anonymized_at: datetime | None
    created_at: datetime
    balance: Decimal = ZERO
    credit_limit: Decimal | None = None
    default_account_id: int | None = None
    bank_name: str | None = None
    branch_code: str | None = None
    bank_account_number: str | None = None
    bank_account_type: str | None = None


class EmailIn(BaseModel):
    to: str = Field(min_length=3, max_length=500)
    subject: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=5000)
    date_from: date | None = None
    date_to: date | None = None


def _balances(db, kind: str) -> dict[int, Decimal]:
    account = system_account(db, "AR_CONTROL" if kind == "customer" else "AP_CONTROL")
    column = GLLine.customer_id if kind == "customer" else GLLine.supplier_id
    rows = db.execute(select(column, func.sum(GLLine.debit), func.sum(GLLine.credit))
                      .where(GLLine.account_id == account.id, column.is_not(None)).group_by(column)).all()
    sign = 1 if kind == "customer" else -1
    return {r[0]: sign * ((r[1] or ZERO) - (r[2] or ZERO)) for r in rows}


def _out(party, kind: str, balance: Decimal = ZERO) -> PartyOut:
    out = PartyOut.model_validate(party)
    out.balance = balance
    if kind == "supplier":
        out.bank_account_number = mask(party.bank_account_number)
    return out


def register(kind: str, model, create_schema, update_schema, module: str) -> None:
    path = f"/{kind}s"

    @router.get(path, response_model=list[PartyOut], name=f"list_{kind}s")
    def list_parties(ctx: Ctx = Depends(require(f"{module}:read")), q: str | None = Query(default=None, max_length=100),
                     include_inactive: bool = False):
        query = select(model).order_by(model.name)
        if not include_inactive:
            query = query.where(model.is_active.is_(True))
        if q:
            like = f"%{q}%"
            query = query.where(or_(model.name.ilike(like), model.code.ilike(like), model.email.ilike(like)))
        balances_ = _balances(ctx.db, kind)
        return [_out(p, kind, balances_.get(p.id, ZERO)) for p in ctx.db.execute(query).scalars()]

    @router.get(f"{path}/{{party_id}}", response_model=PartyOut, name=f"get_{kind}")
    def get_party(party_id: int, ctx: Ctx = Depends(require(f"{module}:read"))):
        party = ctx.db.get(model, party_id)
        if party is None:
            raise NotFound(f"{kind.capitalize()} not found")
        return _out(party, kind, parties.ledger_balance(ctx.db, kind, party.id))

    @router.post(path, response_model=PartyOut, status_code=201, name=f"create_{kind}")
    def create_party(body: create_schema, ctx: Ctx = Depends(require(f"{module}:write"))):
        party = parties.create(ctx.db, ctx.actor, kind, body)
        ctx.db.commit()
        return _out(party, kind)

    @router.patch(f"{path}/{{party_id}}", response_model=PartyOut, name=f"update_{kind}")
    def update_party(party_id: int, body: update_schema, ctx: Ctx = Depends(require(f"{module}:write"))):
        party = parties.update(ctx.db, ctx.actor, kind, party_id, body)
        ctx.db.commit()
        return _out(party, kind, parties.ledger_balance(ctx.db, kind, party.id))

    @router.delete(f"{path}/{{party_id}}", status_code=204, name=f"delete_{kind}")
    def delete_party(party_id: int, ctx: Ctx = Depends(require(f"{module}:write"))):
        parties.delete(ctx.db, ctx.actor, kind, party_id)
        ctx.db.commit()

    @router.get(f"{path}/{{party_id}}/open-items", name=f"{kind}_open_items")
    def open_items(party_id: int, ctx: Ctx = Depends(require(f"{module}:read")), include_settled: bool = False):
        return allocations.open_items(ctx.db, kind, party_id, include_settled)

    @router.get(f"{path}/{{party_id}}/statement", name=f"{kind}_statement")
    def statement(party_id: int, ctx: Ctx = Depends(require(f"{module}:read")), date_from: date | None = None,
                  date_to: date | None = None, format: str | None = Query(default=None, pattern="^(csv|pdf)$")):
        end = date_to or date.today()
        start = date_from or (end - timedelta(days=90)).replace(day=1)
        result = reports.statement(ctx.db, kind, party_id, start, end)
        if format == "pdf":
            return pdf_response(f"statement-{party_id}-{end.isoformat()}.pdf", pdf.statement_pdf(ctx.db, result))
        if format == "csv":
            keys = [c["key"] for c in result["columns"]]
            return csv_response(f"statement-{party_id}.csv", [c["label"] for c in result["columns"]],
                                [[r["cells"].get(k) for k in keys] for r in result["rows"]])
        return result

    @router.post(f"{path}/{{party_id}}/statement/email", name=f"{kind}_statement_email")
    def email_statement(party_id: int, body: EmailIn, ctx: Ctx = Depends(require(f"{module}:write"))):
        end = body.date_to or date.today()
        start = body.date_from or (end - timedelta(days=90)).replace(day=1)
        result = reports.statement(ctx.db, kind, party_id, start, end)
        company = get_company(ctx.db)
        data = pdf.statement_pdf(ctx.db, result)
        mailer.send(company, body.to, body.subject or f"Statement from {company.trading_name or company.legal_name}",
                    body.message or "Please find your statement attached.",
                    [(f"statement-{end.isoformat()}.pdf", data, "application/pdf")])
        record(ctx.db, ctx.actor, "email", kind, party_id, "Emailed statement")
        ctx.db.commit()
        return {"sent": True}


register("customer", Customer, CustomerIn, CustomerUpdate, "sales")
register("supplier", Supplier, SupplierIn, SupplierUpdate, "purchases")


@router.get("/suppliers/{supplier_id}/bank-details")
def supplier_bank_details(supplier_id: int, ctx: Ctx = Depends(require("purchases:post"))):
    supplier = ctx.db.get(Supplier, supplier_id)
    if supplier is None:
        raise NotFound("Supplier not found")
    record(ctx.db, ctx.actor, "reveal", "supplier", supplier.id, "Viewed supplier bank account number")
    ctx.db.commit()
    return {"bank_name": supplier.bank_name, "branch_code": supplier.branch_code,
            "bank_account_number": supplier.bank_account_number, "bank_account_type": supplier.bank_account_type}


@router.get("/customers-export")
def export_customers(ctx: Ctx = Depends(require("sales:read"))):
    rows = ctx.db.execute(select(Customer).order_by(Customer.code)).scalars().all()
    return csv_response("customers.csv", ["code", "name", "contact", "email", "phone", "vat_number", "city", "currency",
                                          "terms_days", "active"],
                        [[c.code, c.name, c.contact_person, c.email, c.phone, c.vat_number, c.city, c.currency_code,
                          c.payment_terms_days, c.is_active] for c in rows])
