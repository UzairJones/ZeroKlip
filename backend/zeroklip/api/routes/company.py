"""Company settings, the compliance calendar and reference lookups."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from zeroklip.api.common import Model
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Conflict, Invalid
from zeroklip.models import GLTransaction, VatReturn
from zeroklip.sa import validators as v
from zeroklip.sa.banks import UNIVERSAL_BRANCH_CODES
from zeroklip.sa.calendar import build_calendar
from zeroklip.sa.holidays import public_holidays
from zeroklip.sa.vat import VAT201_FIELDS, VAT_CATEGORIES
from zeroklip.services.audit import record
from zeroklip.services.company import extra_holidays, get_company

router = APIRouter(tags=["company"])

EDITABLE = (
    "legal_name", "trading_name", "registration_number", "income_tax_number", "vat_registered", "vat_number",
    "vat_category", "vat_credit_note_mode", "paye_reference", "sdl_reference", "uif_reference", "sdl_liable",
    "has_employees", "physical_address", "postal_address", "city", "province", "postal_code", "country", "phone",
    "email", "website", "financial_year_end_month", "incorporation_date", "small_business_corporation",
    "information_officer_name", "information_officer_email", "information_officer_phone",
    "deputy_information_officer", "invoice_terms", "invoice_footer", "default_bank_account_id",
    "segregation_of_duties", "require_mfa", "allow_negative_stock", "retention_years", "aging_basis",
    "extra_public_holidays", "smtp_host", "smtp_port", "smtp_security", "smtp_username", "smtp_from",
    "assessed_loss_brought_forward",
)


class CompanyOut(Model):
    legal_name: str
    trading_name: str | None
    registration_number: str | None
    income_tax_number: str | None
    vat_registered: bool
    vat_number: str | None
    vat_category: str
    vat_credit_note_mode: str
    vat_lock_date: date | None
    paye_reference: str | None
    sdl_reference: str | None
    uif_reference: str | None
    sdl_liable: bool
    has_employees: bool
    physical_address: str | None
    postal_address: str | None
    city: str
    province: str
    postal_code: str | None
    country: str
    phone: str | None
    email: str | None
    website: str | None
    financial_year_end_month: int
    incorporation_date: date | None
    small_business_corporation: bool
    information_officer_name: str | None
    information_officer_email: str | None
    information_officer_phone: str | None
    deputy_information_officer: str | None
    invoice_terms: str | None
    invoice_footer: str | None
    default_bank_account_id: int | None
    segregation_of_duties: bool
    require_mfa: bool
    allow_negative_stock: bool
    retention_years: int
    aging_basis: str
    extra_public_holidays: list[str]
    smtp_host: str | None
    smtp_port: int | None
    smtp_security: str
    smtp_username: str | None
    smtp_password_set: bool = False
    smtp_from: str | None
    assessed_loss_brought_forward: str


class CompanyUpdate(BaseModel):
    legal_name: str | None = Field(default=None, min_length=3, max_length=200)
    trading_name: str | None = Field(default=None, max_length=200)
    registration_number: str | None = Field(default=None, max_length=20)
    income_tax_number: str | None = Field(default=None, max_length=20)
    vat_registered: bool | None = None
    vat_number: str | None = Field(default=None, max_length=20)
    vat_category: str | None = Field(default=None, pattern="^[A-F]$")
    vat_credit_note_mode: str | None = Field(default=None, pattern="^(SARS|NET)$")
    paye_reference: str | None = Field(default=None, max_length=20)
    sdl_reference: str | None = Field(default=None, max_length=20)
    uif_reference: str | None = Field(default=None, max_length=20)
    sdl_liable: bool | None = None
    has_employees: bool | None = None
    physical_address: str | None = Field(default=None, max_length=500)
    postal_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=80)
    province: str | None = Field(default=None, max_length=40)
    postal_code: str | None = Field(default=None, max_length=10)
    country: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=200)
    financial_year_end_month: int | None = Field(default=None, ge=1, le=12)
    incorporation_date: date | None = None
    small_business_corporation: bool | None = None
    information_officer_name: str | None = Field(default=None, max_length=200)
    information_officer_email: str | None = Field(default=None, max_length=200)
    information_officer_phone: str | None = Field(default=None, max_length=30)
    deputy_information_officer: str | None = Field(default=None, max_length=200)
    invoice_terms: str | None = Field(default=None, max_length=2000)
    invoice_footer: str | None = Field(default=None, max_length=1000)
    default_bank_account_id: int | None = None
    segregation_of_duties: bool | None = None
    require_mfa: bool | None = None
    allow_negative_stock: bool | None = None
    retention_years: int | None = Field(default=None, ge=5, le=30)
    aging_basis: str | None = Field(default=None, pattern="^(invoice_date|due_date)$")
    extra_public_holidays: list[date] | None = None
    smtp_host: str | None = Field(default=None, max_length=200)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_security: str | None = Field(default=None, pattern="^(starttls|ssl|none)$")
    smtp_username: str | None = Field(default=None, max_length=200)
    smtp_password: str | None = Field(default=None, max_length=200)
    smtp_from: str | None = Field(default=None, max_length=200)
    assessed_loss_brought_forward: str | None = Field(default=None, max_length=20)

    @field_validator("*", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        return None if isinstance(value, str) and value.strip() == "" else value


def company_out(company) -> CompanyOut:
    data = {key: getattr(company, key) for key in CompanyOut.model_fields if hasattr(company, key)}
    data["extra_public_holidays"] = [str(x) for x in (company.extra_public_holidays or [])]
    data["smtp_password_set"] = bool(company.smtp_password)
    data["assessed_loss_brought_forward"] = str(company.assessed_loss_brought_forward or "0.00")
    return CompanyOut(**data)


@router.get("/company", response_model=CompanyOut)
def get_settings_(ctx: Ctx = Depends(require("settings:read"))):
    return company_out(get_company(ctx.db))


@router.put("/company", response_model=CompanyOut)
def update_settings(body: CompanyUpdate, ctx: Ctx = Depends(require("settings:write"))):
    company = get_company(ctx.db)
    sent = body.model_dump(exclude_unset=True)
    security_fields = {"require_mfa", "segregation_of_duties", "retention_years"}
    if security_fields & sent.keys() and not ctx.can("users:manage"):
        raise Invalid("Only an administrator can change security and retention settings")
    checks = {
        "vat_number": v.vat_number_problem, "income_tax_number": v.tax_number_problem,
        "registration_number": v.company_registration_problem, "paye_reference": v.paye_reference_problem,
        "email": v.email_problem, "information_officer_email": v.email_problem, "smtp_from": v.email_problem,
    }
    for key, check in checks.items():
        value = sent.get(key)
        if value:
            problem = check(value)
            if problem:
                raise Invalid(f"{key.replace('_', ' ').capitalize()}: {problem}")
    if "financial_year_end_month" in sent and sent["financial_year_end_month"] != company.financial_year_end_month:
        if ctx.db.execute(select(GLTransaction.id).limit(1)).first():
            raise Conflict("The financial year-end can only change before anything has been posted")
        from zeroklip.models import FiscalYear, Period

        for period in ctx.db.execute(select(Period)).scalars():
            ctx.db.delete(period)
        for year in ctx.db.execute(select(FiscalYear)).scalars():
            ctx.db.delete(year)
        ctx.db.flush()
    if sent.get("vat_registered") is True and not (sent.get("vat_number") or company.vat_number):
        raise Invalid("Enter the VAT registration number (10 digits starting with 4)")
    if sent.get("default_bank_account_id") is not None:
        from zeroklip.models import BankAccount

        if ctx.db.get(BankAccount, sent["default_bank_account_id"]) is None:
            raise Invalid("Choose an existing bank account for invoices")
    if "assessed_loss_brought_forward" in sent:
        from decimal import Decimal, InvalidOperation

        try:
            sent["assessed_loss_brought_forward"] = Decimal(sent["assessed_loss_brought_forward"] or "0").quantize(Decimal("0.01"))
        except InvalidOperation:
            raise Invalid("Assessed loss must be an amount") from None
    if "extra_public_holidays" in sent and sent["extra_public_holidays"] is not None:
        sent["extra_public_holidays"] = sorted({d.isoformat() for d in sent["extra_public_holidays"]})
    changed = []
    for key, value in sent.items():
        if key == "smtp_password":
            if value:
                company.smtp_password = value
                changed.append(key)
            continue
        if key in EDITABLE and getattr(company, key) != value:
            if key in {"legal_name", "city", "province", "country", "vat_category", "smtp_security",
                       "vat_credit_note_mode", "aging_basis"} and value is None:
                continue
            setattr(company, key, value)
            changed.append(key)
    # The mail password only ever goes to the server it was entered for: changing where mail goes
    # (server, port, encryption or account) forgets it unless a new one is sent with the change.
    if {"smtp_host", "smtp_port", "smtp_security", "smtp_username"} & set(changed) and not sent.get("smtp_password"):
        if company.smtp_password:
            company.smtp_password = None
            changed.append("smtp_password (cleared)")
    if company.smtp_security == "none" and company.smtp_username and company.smtp_password:
        raise Invalid("Without encryption the mail password would cross the network in clear. "
                      "Choose STARTTLS or SSL/TLS, or remove the username for a local relay.")
    if "financial_year_end_month" in changed:
        from zeroklip.services.periods import create_year

        create_year(ctx.db, date.today(), company.financial_year_end_month)
    record(ctx.db, ctx.actor, "update", "company", 1, "Updated company settings", {"changed": changed})
    ctx.db.commit()
    return company_out(company)


@router.get("/compliance/calendar")
def compliance_calendar(
    ctx: Ctx = Depends(require("dashboard:read")),
    date_from: date | None = None,
    months: int = Query(default=12, ge=1, le=24),
):
    company = get_company(ctx.db)
    start = date_from or date.today() - timedelta(days=31)
    end = start + timedelta(days=31 * months)
    items = build_calendar(
        start=start, end=end, vat_registered=company.vat_registered, vat_category=company.vat_category,
        year_end_month=company.financial_year_end_month, has_employees=company.has_employees,
        incorporation_date=company.incorporation_date, extra_holidays=extra_holidays(company),
    )
    submitted = {(r.period_start, r.period_end) for r in
                 ctx.db.execute(select(VatReturn).where(VatReturn.status == "SUBMITTED")).scalars()}
    from zeroklip.models import PayrollRun

    paid_emp201 = {(r.period_year, r.period_month) for r in
                   ctx.db.execute(select(PayrollRun).where(PayrollRun.emp201_gl_transaction_id.is_not(None))).scalars()}
    today = date.today()
    result = []
    for item in items:
        if item.category == "VAT" and (item.period_start, item.period_end) in submitted:
            item.done = True
        if item.category == "Payroll" and item.title.startswith("EMP201") and item.period_start and \
                (item.period_start.year, item.period_start.month) in paid_emp201:
            item.done = True
        data = item.as_dict()
        data["status"] = "done" if item.done else ("overdue" if item.due < today else
                                                    "due_soon" if item.due <= today + timedelta(days=14) else "upcoming")
        result.append(data)
    return result


@router.get("/meta")
def meta(ctx: Ctx = Depends(require(None))):
    company = get_company(ctx.db)
    year = date.today().year
    return {
        "vat_categories": {k: label for k, (_, _, label) in VAT_CATEGORIES.items()},
        "vat201_fields": [{"field": f, "label": label, "section": s} for f, label, s in VAT201_FIELDS],
        "bank_branch_codes": UNIVERSAL_BRANCH_CODES,
        "public_holidays": [
            {"date": d.isoformat(), "name": name}
            for y in (year, year + 1) for d, name in public_holidays(y, extra_holidays(company)).items()
        ],
        "provinces": ["Eastern Cape", "Free State", "Gauteng", "KwaZulu-Natal", "Limpopo", "Mpumalanga",
                      "North West", "Northern Cape", "Western Cape"],
    }
