"""Chart of accounts, VAT codes, cost centres, currencies, periods, journals, GL browser."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import Code, LongText, Model, MoneyIn, Name, PercentIn, RateIn
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import (
    Account,
    CostCentre,
    Currency,
    ExchangeRate,
    FiscalYear,
    GLLine,
    GLTransaction,
    JournalEntry,
    Period,
    TaxCode,
)
from zeroklip.models.ledger import SUB_TYPES
from zeroklip.money import ZERO
from zeroklip.services import balances, ledger, periods
from zeroklip.services.audit import record
from zeroklip.services.company import get_company

router = APIRouter(tags=["ledger"])

# ---------------------------------------------------------------- accounts


class AccountOut(Model):
    id: int
    code: str
    name: str
    account_type: str
    sub_type: str
    description: str | None
    is_active: bool
    is_system: bool
    system_key: str | None
    default_tax_code_id: int | None
    tax_non_deductible: bool
    balance: Decimal | None = None


class AccountCreate(BaseModel):
    code: Code
    name: Name
    account_type: str
    sub_type: str
    description: LongText | None = None
    default_tax_code_id: int | None = None
    tax_non_deductible: bool = False


class AccountUpdate(BaseModel):
    code: Code | None = None
    name: Name | None = None
    account_type: str | None = None
    sub_type: str | None = None
    description: LongText | None = None
    default_tax_code_id: int | None = None
    tax_non_deductible: bool | None = None
    is_active: bool | None = None


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(ctx: Ctx = Depends(require("ledger:read")), include_inactive: bool = False,
                  with_balances: bool = False):
    query = select(Account).order_by(Account.code)
    if not include_inactive:
        query = query.where(Account.is_active.is_(True))
    accounts = ctx.db.execute(query).scalars().all()
    result = [AccountOut.model_validate(a) for a in accounts]
    if with_balances:
        today = date.today()
        year = periods.year_for(ctx.db, today)
        all_time = balances.movements(ctx.db, end=today)
        ytd = balances.movements(ctx.db, start=year.start_date, end=today) if year else {}
        for item in result:
            source = ytd if item.account_type in ("INCOME", "EXPENSE") else all_time
            item.balance = balances.net(source.get(item.id))
    return result


@router.get("/accounts/types")
def account_types(ctx: Ctx = Depends(require("ledger:read"))):
    return {key: list(values) for key, values in SUB_TYPES.items()}


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(body: AccountCreate, ctx: Ctx = Depends(require("ledger:admin"))):
    account = ledger.create_account(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return account


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: int, body: AccountUpdate, ctx: Ctx = Depends(require("ledger:admin"))):
    account = ledger.update_account(ctx.db, ctx.actor, account_id, body)
    ctx.db.commit()
    return account


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: int, ctx: Ctx = Depends(require("ledger:admin"))):
    ledger.delete_account(ctx.db, ctx.actor, account_id)
    ctx.db.commit()


# ---------------------------------------------------------------- tax codes


class TaxCodeOut(Model):
    id: int
    code: str
    name: str
    description: str | None
    rate: Decimal
    direction: str
    vat201_field: str | None
    tax_only: bool
    claimable: bool
    is_active: bool
    is_system: bool


class TaxCodeCreate(BaseModel):
    code: Code
    name: Name
    description: LongText | None = None
    rate: PercentIn
    direction: str = Field(pattern="^(OUTPUT|INPUT)$")
    vat201_field: str | None = Field(default=None, pattern="^(1|1A|2|2A|3|10|12|14|14A|15|15A|16|18)$")
    tax_only: bool = False
    claimable: bool = True


class TaxCodeUpdate(BaseModel):
    name: Name | None = None
    description: LongText | None = None
    is_active: bool | None = None
    rate: PercentIn | None = None


@router.get("/tax-codes", response_model=list[TaxCodeOut])
def list_tax_codes(ctx: Ctx = Depends(require(None)), include_inactive: bool = False):
    query = select(TaxCode).order_by(TaxCode.sort_order, TaxCode.code)
    if not include_inactive:
        query = query.where(TaxCode.is_active.is_(True))
    return ctx.db.execute(query).scalars().all()


@router.post("/tax-codes", response_model=TaxCodeOut, status_code=201)
def create_tax_code(body: TaxCodeCreate, ctx: Ctx = Depends(require("ledger:admin"))):
    if ctx.db.execute(select(TaxCode.id).where(TaxCode.code == body.code)).first():
        raise Conflict("That tax code already exists")
    code = TaxCode(**body.model_dump(), is_system=False, sort_order=100)
    ctx.db.add(code)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "tax_code", code.id, f"Created VAT code {code.code}")
    ctx.db.commit()
    return code


@router.patch("/tax-codes/{code_id}", response_model=TaxCodeOut)
def update_tax_code(code_id: int, body: TaxCodeUpdate, ctx: Ctx = Depends(require("ledger:admin"))):
    code = ctx.db.get(TaxCode, code_id)
    if code is None:
        raise NotFound("VAT code not found")
    sent = body.model_dump(exclude_unset=True)
    if "rate" in sent and sent["rate"] != code.rate:
        used = ctx.db.execute(select(GLLine.id).where(GLLine.tax_code_id == code.id).limit(1)).first()
        if used:
            raise Conflict("This code has been used; create a new code for a new rate so history stays correct")
    for key, value in sent.items():
        setattr(code, key, value)
    record(ctx.db, ctx.actor, "update", "tax_code", code.id, f"Updated VAT code {code.code}", {"changed": sorted(sent)})
    ctx.db.commit()
    return code


# ---------------------------------------------------------------- cost centres


class CostCentreOut(Model):
    id: int
    code: str
    name: str
    is_active: bool


class CostCentreIn(BaseModel):
    code: Code
    name: Name
    is_active: bool = True


@router.get("/cost-centres", response_model=list[CostCentreOut])
def list_cost_centres(ctx: Ctx = Depends(require(None))):
    return ctx.db.execute(select(CostCentre).order_by(CostCentre.code)).scalars().all()


@router.post("/cost-centres", response_model=CostCentreOut, status_code=201)
def create_cost_centre(body: CostCentreIn, ctx: Ctx = Depends(require("ledger:admin"))):
    centre = CostCentre(**body.model_dump())
    ctx.db.add(centre)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "cost_centre", centre.id, f"Created cost centre {centre.code}")
    ctx.db.commit()
    return centre


@router.put("/cost-centres/{centre_id}", response_model=CostCentreOut)
def update_cost_centre(centre_id: int, body: CostCentreIn, ctx: Ctx = Depends(require("ledger:admin"))):
    centre = ctx.db.get(CostCentre, centre_id)
    if centre is None:
        raise NotFound("Cost centre not found")
    for key, value in body.model_dump().items():
        setattr(centre, key, value)
    record(ctx.db, ctx.actor, "update", "cost_centre", centre.id, f"Updated cost centre {centre.code}")
    ctx.db.commit()
    return centre


# ---------------------------------------------------------------- currencies


class CurrencyOut(Model):
    code: str
    name: str
    symbol: str
    is_active: bool
    latest_rate: Decimal | None = None
    latest_rate_date: date | None = None


class CurrencyUpdate(BaseModel):
    is_active: bool


class RateOut(Model):
    id: int
    currency_code: str
    rate_date: date
    rate: Decimal
    source: str | None


class RateIn_(BaseModel):
    currency_code: str = Field(min_length=3, max_length=3)
    rate_date: date
    rate: RateIn
    source: str | None = Field(default=None, max_length=60)


def latest_rate(db, currency_code: str, on: date | None = None) -> ExchangeRate | None:
    query = select(ExchangeRate).where(ExchangeRate.currency_code == currency_code)
    if on:
        query = query.where(ExchangeRate.rate_date <= on)
    return db.execute(query.order_by(ExchangeRate.rate_date.desc()).limit(1)).scalar_one_or_none()


@router.get("/currencies", response_model=list[CurrencyOut])
def list_currencies(ctx: Ctx = Depends(require(None))):
    result = []
    for currency in ctx.db.execute(select(Currency).order_by(Currency.code != "ZAR", Currency.code)).scalars():
        item = CurrencyOut.model_validate(currency)
        rate = latest_rate(ctx.db, currency.code)
        if currency.code == "ZAR":
            item.latest_rate, item.latest_rate_date = Decimal("1"), None
        elif rate:
            item.latest_rate, item.latest_rate_date = rate.rate, rate.rate_date
        result.append(item)
    return result


@router.patch("/currencies/{code}", response_model=CurrencyOut)
def update_currency(code: str, body: CurrencyUpdate, ctx: Ctx = Depends(require("ledger:admin"))):
    currency = ctx.db.get(Currency, code)
    if currency is None:
        raise NotFound("Currency not found")
    if code == "ZAR" and not body.is_active:
        raise Conflict("The rand is the base currency")
    currency.is_active = body.is_active
    ctx.db.commit()
    return currency


@router.get("/exchange-rates", response_model=list[RateOut])
def list_rates(ctx: Ctx = Depends(require(None)), currency_code: str | None = None,
               limit: int = Query(default=200, le=2000)):
    query = select(ExchangeRate)
    if currency_code:
        query = query.where(ExchangeRate.currency_code == currency_code)
    return ctx.db.execute(query.order_by(ExchangeRate.rate_date.desc()).limit(limit)).scalars().all()


@router.get("/exchange-rates/lookup")
def lookup_rate(currency_code: str, on: date, ctx: Ctx = Depends(require(None))):
    if currency_code == "ZAR":
        return {"rate": "1", "rate_date": None}
    rate = latest_rate(ctx.db, currency_code, on)
    return {"rate": str(rate.rate) if rate else None, "rate_date": rate.rate_date.isoformat() if rate else None}


@router.post("/exchange-rates", response_model=RateOut, status_code=201)
def save_rate(body: RateIn_, ctx: Ctx = Depends(require("ledger:write"))):
    if body.currency_code == "ZAR":
        raise Invalid("The rand is the base currency (rate 1)")
    if ctx.db.get(Currency, body.currency_code) is None:
        raise NotFound("Unknown currency")
    existing = ctx.db.execute(select(ExchangeRate).where(ExchangeRate.currency_code == body.currency_code,
                                                         ExchangeRate.rate_date == body.rate_date)).scalar_one_or_none()
    if existing:
        existing.rate = body.rate
        existing.source = body.source
        rate = existing
    else:
        rate = ExchangeRate(**body.model_dump())
        ctx.db.add(rate)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "save", "exchange_rate", rate.id,
           f"Rate {body.currency_code} {body.rate} on {body.rate_date.isoformat()}")
    ctx.db.commit()
    return rate


# ---------------------------------------------------------------- periods


class PeriodOut(Model):
    id: int
    number: int
    start_date: date
    end_date: date
    is_locked: bool


class YearOut(Model):
    id: int
    name: str
    start_date: date
    end_date: date
    is_closed: bool
    closed_at: datetime | None
    periods: list[PeriodOut]


class YearCreate(BaseModel):
    containing: date


class LockThrough(BaseModel):
    through: date


@router.get("/fiscal-years", response_model=list[YearOut])
def list_years(ctx: Ctx = Depends(require("ledger:read"))):
    return ctx.db.execute(select(FiscalYear).order_by(FiscalYear.start_date.desc())).scalars().all()


@router.post("/fiscal-years", response_model=YearOut, status_code=201)
def create_year(body: YearCreate, ctx: Ctx = Depends(require("ledger:admin"))):
    company = get_company(ctx.db)
    year = periods.create_year(ctx.db, body.containing, company.financial_year_end_month)
    record(ctx.db, ctx.actor, "create", "fiscal_year", year.id, f"Created financial year {year.name}")
    ctx.db.commit()
    return year


@router.post("/fiscal-years/{year_id}/close", response_model=YearOut)
def close_year(year_id: int, ctx: Ctx = Depends(require("ledger:admin"))):
    year = periods.close_year(ctx.db, ctx.actor, year_id)
    ctx.db.commit()
    return year


@router.post("/fiscal-years/{year_id}/reopen", response_model=YearOut)
def reopen_year(year_id: int, ctx: Ctx = Depends(require("users:manage"))):
    year = periods.reopen_year(ctx.db, ctx.actor, year_id)
    ctx.db.commit()
    return year


@router.post("/periods/{period_id}/lock", response_model=PeriodOut)
def lock_period(period_id: int, ctx: Ctx = Depends(require("ledger:admin"))):
    period = periods.set_locked(ctx.db, ctx.actor, period_id, True)
    ctx.db.commit()
    return period


@router.post("/periods/{period_id}/unlock", response_model=PeriodOut)
def unlock_period(period_id: int, ctx: Ctx = Depends(require("ledger:admin"))):
    period = periods.set_locked(ctx.db, ctx.actor, period_id, False)
    ctx.db.commit()
    return period


@router.post("/periods/lock-through")
def lock_through(body: LockThrough, ctx: Ctx = Depends(require("ledger:admin"))):
    count = periods.lock_through(ctx.db, ctx.actor, body.through)
    ctx.db.commit()
    return {"locked": count}


# ---------------------------------------------------------------- journals


class JournalLineIn(BaseModel):
    account_id: int
    description: str | None = Field(default=None, max_length=300)
    debit: MoneyIn | None = Field(default=None, ge=0)
    credit: MoneyIn | None = Field(default=None, ge=0)
    tax_code_id: int | None = None
    cost_centre_id: int | None = None


class JournalIn(BaseModel):
    journal_date: date
    reference: str | None = Field(default=None, max_length=60)
    description: str = Field(min_length=3, max_length=300)
    is_opening_balance: bool = False
    lines: list[JournalLineIn] = Field(min_length=2, max_length=500)


class JournalLineOut(Model):
    id: int
    line_no: int
    account_id: int
    description: str | None
    debit: Decimal
    credit: Decimal
    tax_code_id: int | None
    cost_centre_id: int | None


class JournalOut(Model):
    id: int
    number: str | None
    journal_date: date
    reference: str | None
    description: str
    status: str
    is_opening_balance: bool
    gl_transaction_id: int | None
    reversal_gl_transaction_id: int | None
    created_by_id: int | None
    posted_by_id: int | None
    posted_at: datetime | None
    created_at: datetime
    lines: list[JournalLineOut]
    total_debit: Decimal = ZERO
    total_credit: Decimal = ZERO


class ReverseIn(BaseModel):
    reversal_date: date


def journal_out(journal: JournalEntry) -> JournalOut:
    out = JournalOut.model_validate(journal)
    out.total_debit = sum((l.debit for l in journal.lines), ZERO)
    out.total_credit = sum((l.credit for l in journal.lines), ZERO)
    return out


@router.get("/journals")
def list_journals(ctx: Ctx = Depends(require("ledger:read")), status: str | None = None,
                  q: str | None = Query(default=None, max_length=100),
                  limit: int = Query(default=100, le=1000), offset: int = 0):
    query = select(JournalEntry)
    if status:
        query = query.where(JournalEntry.status == status)
    if q:
        query = query.where(or_(JournalEntry.description.ilike(f"%{q}%"), JournalEntry.number.ilike(f"%{q}%"),
                                JournalEntry.reference.ilike(f"%{q}%")))
    total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = ctx.db.execute(query.order_by(JournalEntry.journal_date.desc(), JournalEntry.id.desc())
                          .limit(limit).offset(offset)).scalars().all()
    return {"items": [journal_out(j) for j in rows], "total": total}


@router.get("/journals/{journal_id}", response_model=JournalOut)
def get_journal(journal_id: int, ctx: Ctx = Depends(require("ledger:read"))):
    journal = ctx.db.get(JournalEntry, journal_id)
    if journal is None:
        raise NotFound("Journal not found")
    return journal_out(journal)


@router.post("/journals", response_model=JournalOut, status_code=201)
def create_journal(body: JournalIn, ctx: Ctx = Depends(require("ledger:write"))):
    journal = ledger.save_journal(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return journal_out(journal)


@router.put("/journals/{journal_id}", response_model=JournalOut)
def update_journal(journal_id: int, body: JournalIn, ctx: Ctx = Depends(require("ledger:write"))):
    journal = ledger.save_journal(ctx.db, ctx.actor, body, journal_id)
    ctx.db.commit()
    return journal_out(journal)


@router.post("/journals/{journal_id}/post", response_model=JournalOut)
def post_journal(journal_id: int, ctx: Ctx = Depends(require("ledger:post"))):
    journal = ledger.post_journal(ctx.db, ctx.actor, journal_id)
    ctx.db.commit()
    return journal_out(journal)


@router.post("/journals/{journal_id}/reverse", response_model=JournalOut)
def reverse_journal(journal_id: int, body: ReverseIn, ctx: Ctx = Depends(require("ledger:post"))):
    journal = ledger.reverse_journal(ctx.db, ctx.actor, journal_id, body.reversal_date)
    ctx.db.commit()
    return journal_out(journal)


@router.delete("/journals/{journal_id}", status_code=204)
def delete_journal(journal_id: int, ctx: Ctx = Depends(require("ledger:write"))):
    ledger.delete_journal(ctx.db, ctx.actor, journal_id)
    ctx.db.commit()


# ---------------------------------------------------------------- GL browser


class GLLineOut(Model):
    id: int
    line_no: int
    account_id: int
    account_code: str = ""
    account_name: str = ""
    debit: Decimal
    credit: Decimal
    description: str | None
    customer_id: int | None
    supplier_id: int | None
    tax_code_id: int | None
    cost_centre_id: int | None
    currency_code: str | None
    foreign_amount: Decimal | None


class GLTransactionOut(Model):
    id: int
    txn_date: date
    source_type: str
    source_id: int | None
    reference: str | None
    description: str
    reverses_id: int | None
    reversed_by_id: int | None = None
    created_by_id: int | None
    created_at: datetime
    total: Decimal = ZERO
    lines: list[GLLineOut] = []


def gl_out(db, txn: GLTransaction, with_lines: bool) -> GLTransactionOut:
    out = GLTransactionOut.model_validate({**{k: getattr(txn, k) for k in (
        "id", "txn_date", "source_type", "source_id", "reference", "description", "reverses_id",
        "created_by_id", "created_at")}, "lines": []})
    out.total = sum((l.debit for l in txn.lines), ZERO)
    out.reversed_by_id = db.execute(select(GLTransaction.id).where(GLTransaction.reverses_id == txn.id)).scalar()
    if with_lines:
        for line in txn.lines:
            item = GLLineOut.model_validate(line)
            item.account_code, item.account_name = line.account.code, line.account.name
            out.lines.append(item)
    return out


@router.get("/gl/transactions")
def list_gl(ctx: Ctx = Depends(require("ledger:read")), date_from: date | None = None, date_to: date | None = None,
            source_type: str | None = None, account_id: int | None = None,
            q: str | None = Query(default=None, max_length=100),
            limit: int = Query(default=100, le=1000), offset: int = 0):
    query = select(GLTransaction)
    if date_from:
        query = query.where(GLTransaction.txn_date >= date_from)
    if date_to:
        query = query.where(GLTransaction.txn_date <= date_to)
    if source_type:
        query = query.where(GLTransaction.source_type == source_type)
    if account_id:
        query = query.where(GLTransaction.id.in_(select(GLLine.transaction_id).where(GLLine.account_id == account_id)))
    if q:
        query = query.where(or_(GLTransaction.description.ilike(f"%{q}%"), GLTransaction.reference.ilike(f"%{q}%")))
    total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = ctx.db.execute(query.order_by(GLTransaction.txn_date.desc(), GLTransaction.id.desc())
                          .limit(limit).offset(offset)).scalars().all()
    return {"items": [gl_out(ctx.db, t, with_lines=False) for t in rows], "total": total}


@router.get("/gl/transactions/{txn_id}", response_model=GLTransactionOut)
def get_gl(txn_id: int, ctx: Ctx = Depends(require("ledger:read"))):
    txn = ctx.db.get(GLTransaction, txn_id)
    if txn is None:
        raise NotFound("Transaction not found")
    return gl_out(ctx.db, txn, with_lines=True)
