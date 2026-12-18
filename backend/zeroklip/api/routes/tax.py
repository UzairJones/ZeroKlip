"""VAT201 returns, income tax estimates and tax adjustments, currency revaluation."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import Model, MoneyIn, RateIn, csv_response
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import NotFound
from zeroklip.models import TaxAdjustment, VatReturn
from zeroklip.sa.vat import periods_between
from zeroklip.services import fx, reports, vat
from zeroklip.services.audit import record
from zeroklip.services.company import get_company

router = APIRouter(tags=["tax"])


class PrepareIn(BaseModel):
    period_start: date
    period_end: date


class SubmitIn(BaseModel):
    sars_reference: str | None = Field(default=None, max_length=60)
    transfer_date: date | None = None


class ReopenIn(BaseModel):
    reason: str = Field(min_length=10, max_length=300)


class ReturnOut(Model):
    id: int
    period_start: date
    period_end: date
    status: str
    fields: dict | None
    submitted_at: datetime | None
    submitted_by_id: int | None
    sars_reference: str | None
    gl_transaction_id: int | None
    notes: str | None


@router.get("/vat/periods")
def vat_periods(ctx: Ctx = Depends(require("tax:read"))):
    company = get_company(ctx.db)
    today = date.today()
    returns = {(r.period_start, r.period_end): r for r in ctx.db.execute(select(VatReturn)).scalars()}
    result = []
    for start, end in periods_between(date(today.year - 2, today.month, 1), today, company.vat_category,
                                      company.financial_year_end_month):
        existing = returns.get((start, end))
        result.append({"period_start": start, "period_end": end, "due_date": vat.efiling_due_date(end),
                       "return_id": existing.id if existing else None,
                       "status": existing.status if existing else "NOT_PREPARED"})
    return list(reversed(result))


@router.get("/vat/compute")
def vat_compute(period_start: date, period_end: date, ctx: Ctx = Depends(require("tax:read")),
                format: str | None = Query(default=None, pattern="^(csv)$")):
    result = vat.compute(ctx.db, period_start, period_end)
    if format == "csv":
        return csv_response(f"vat-detail-{period_start}-{period_end}.csv",
                            ["date", "reference", "journal", "source", "vat code", "kind", "excl. VAT", "VAT", "VAT201 fields"],
                            [[d["date"], d["reference"], d["transaction_id"], d["source_type"], d["tax_code"], d["kind"],
                              d["base"], d["tax"], d["fields"]] for d in result["detail"]])
    return result


@router.get("/vat/returns", response_model=list[ReturnOut])
def list_returns(ctx: Ctx = Depends(require("tax:read"))):
    return ctx.db.execute(select(VatReturn).order_by(VatReturn.period_start.desc())).scalars().all()


@router.post("/vat/returns", response_model=ReturnOut, status_code=201)
def prepare_return(body: PrepareIn, ctx: Ctx = Depends(require("tax:write"))):
    vat_return = vat.prepare(ctx.db, ctx.actor, body.period_start, body.period_end)
    ctx.db.commit()
    return vat_return


@router.get("/vat/returns/{return_id}", response_model=ReturnOut)
def get_return(return_id: int, ctx: Ctx = Depends(require("tax:read"))):
    vat_return = ctx.db.get(VatReturn, return_id)
    if vat_return is None:
        raise NotFound("VAT return not found")
    return vat_return


@router.post("/vat/returns/{return_id}/submit", response_model=ReturnOut)
def submit_return(return_id: int, body: SubmitIn, ctx: Ctx = Depends(require("tax:submit"))):
    vat_return = vat.submit(ctx.db, ctx.actor, return_id, body.sars_reference, body.transfer_date)
    ctx.db.commit()
    return vat_return


@router.post("/vat/returns/{return_id}/reopen", response_model=ReturnOut)
def reopen_return(return_id: int, body: ReopenIn, ctx: Ctx = Depends(require("users:manage"))):
    vat_return = vat.reopen(ctx.db, ctx.actor, return_id, body.reason)
    ctx.db.commit()
    return vat_return


# ---------------------------------------------------------------- income tax


class AdjustmentIn(BaseModel):
    fiscal_year_id: int
    description: str = Field(min_length=3, max_length=200)
    amount: MoneyIn
    reference: str | None = Field(default=None, max_length=100)


class AdjustmentOut(AdjustmentIn, Model):
    id: int


@router.get("/income-tax/estimate")
def income_tax(fiscal_year_id: int, ctx: Ctx = Depends(require("tax:read"))):
    return reports.income_tax_estimate(ctx.db, fiscal_year_id)


@router.get("/income-tax/adjustments", response_model=list[AdjustmentOut])
def list_adjustments(fiscal_year_id: int, ctx: Ctx = Depends(require("tax:read"))):
    return ctx.db.execute(select(TaxAdjustment).where(TaxAdjustment.fiscal_year_id == fiscal_year_id)
                          .order_by(TaxAdjustment.id)).scalars().all()


@router.post("/income-tax/adjustments", response_model=AdjustmentOut, status_code=201)
def add_adjustment(body: AdjustmentIn, ctx: Ctx = Depends(require("tax:write"))):
    adjustment = TaxAdjustment(**body.model_dump())
    ctx.db.add(adjustment)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "tax_adjustment", adjustment.id, f"Tax adjustment: {body.description}")
    ctx.db.commit()
    return adjustment


@router.delete("/income-tax/adjustments/{adjustment_id}", status_code=204)
def delete_adjustment(adjustment_id: int, ctx: Ctx = Depends(require("tax:write"))):
    adjustment = ctx.db.get(TaxAdjustment, adjustment_id)
    if adjustment is None:
        raise NotFound("Adjustment not found")
    record(ctx.db, ctx.actor, "delete", "tax_adjustment", adjustment.id, f"Removed tax adjustment {adjustment.description}")
    ctx.db.delete(adjustment)
    ctx.db.commit()


# ---------------------------------------------------------------- currency revaluation


class RevalueIn(BaseModel):
    as_at: date
    rates: dict[str, RateIn] = Field(min_length=1, max_length=50)


@router.post("/fx/revaluation/preview")
def fx_preview(body: RevalueIn, ctx: Ctx = Depends(require("ledger:read"))):
    rows = fx.preview(ctx.db, body.as_at, body.rates)
    return {"rows": rows, "total": sum((r["difference"] if r["kind"] == "customer" else -r["difference"] for r in rows),
                                       Decimal(0))}


@router.post("/fx/revaluation")
def fx_post(body: RevalueIn, ctx: Ctx = Depends(require("ledger:post"))):
    result = fx.revalue(ctx.db, ctx.actor, body.as_at, body.rates)
    ctx.db.commit()
    return result
