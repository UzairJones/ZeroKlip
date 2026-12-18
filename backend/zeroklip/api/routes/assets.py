"""Fixed assets, asset categories, depreciation runs, disposals, SARS wear-and-tear."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import LongText, Model, MoneyIn, Name, PercentIn
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Invalid, NotFound
from zeroklip.models import AssetCategory, DepreciationEntry, DepreciationRun, FiscalYear, FixedAsset
from zeroklip.models.assets import DEPRECIATION_METHODS
from zeroklip.services import assets
from zeroklip.services.audit import record

router = APIRouter(tags=["assets"])


class CategoryIn(BaseModel):
    name: Name
    asset_account_id: int
    accumulated_account_id: int
    expense_account_id: int
    method: str = "STRAIGHT_LINE"
    useful_life_months: int = Field(default=36, ge=1, le=600)
    reducing_rate: PercentIn | None = None
    tax_write_off_years: int | None = Field(default=None, ge=1, le=50)
    is_active: bool = True


class CategoryOut(CategoryIn, Model):
    id: int


class AssetIn(BaseModel):
    asset_number: str | None = Field(default=None, max_length=20)
    name: Name
    description: LongText | None = None
    category_id: int
    serial_number: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=120)
    acquisition_date: date
    cost: MoneyIn = Field(gt=0)
    residual_value: MoneyIn | None = Field(default=None, ge=0)
    method: str | None = None
    useful_life_months: int | None = Field(default=None, ge=1, le=600)
    reducing_rate: PercentIn | None = None
    depreciation_start_date: date | None = None
    opening_accumulated: MoneyIn | None = Field(default=None, ge=0)
    tax_write_off_years: int | None = Field(default=None, ge=1, le=50)
    tax_opening_allowances: MoneyIn | None = Field(default=None, ge=0)
    supplier_document_id: int | None = None
    notes: LongText | None = None


class AssetUpdate(BaseModel):
    name: Name | None = None
    description: LongText | None = None
    serial_number: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=120)
    residual_value: MoneyIn | None = Field(default=None, ge=0)
    useful_life_months: int | None = Field(default=None, ge=1, le=600)
    reducing_rate: PercentIn | None = None
    tax_write_off_years: int | None = Field(default=None, ge=1, le=50)
    notes: LongText | None = None
    category_id: int | None = None
    cost: MoneyIn | None = Field(default=None, gt=0)
    acquisition_date: date | None = None
    depreciation_start_date: date | None = None
    opening_accumulated: MoneyIn | None = Field(default=None, ge=0)


class AssetOut(Model):
    id: int
    asset_number: str
    name: str
    description: str | None
    category_id: int
    serial_number: str | None
    location: str | None
    acquisition_date: date
    cost: Decimal
    residual_value: Decimal
    method: str
    useful_life_months: int
    reducing_rate: Decimal | None
    depreciation_start_date: date
    opening_accumulated: Decimal
    tax_write_off_years: int | None
    tax_opening_allowances: Decimal
    supplier_document_id: int | None
    status: str
    disposal_date: date | None
    disposal_proceeds: Decimal | None
    notes: str | None
    accumulated: Decimal = Decimal(0)
    book_value: Decimal = Decimal(0)
    last_depreciated: date | None = None


class DisposeIn(BaseModel):
    disposal_date: date
    proceeds: MoneyIn | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=500)


class RunIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


def asset_out(db, asset: FixedAsset) -> AssetOut:
    out = AssetOut.model_validate(asset)
    out.accumulated = assets.accumulated(db, asset)
    out.book_value = asset.cost - out.accumulated if asset.status == "ACTIVE" else Decimal(0)
    out.last_depreciated = assets.last_entry(db, asset)
    return out


@router.get("/asset-categories", response_model=list[CategoryOut])
def list_categories(ctx: Ctx = Depends(require("assets:read"))):
    return ctx.db.execute(select(AssetCategory).order_by(AssetCategory.name)).scalars().all()


@router.post("/asset-categories", response_model=CategoryOut, status_code=201)
def create_category(body: CategoryIn, ctx: Ctx = Depends(require("assets:write"))):
    if body.method not in DEPRECIATION_METHODS:
        raise Invalid(f"Method must be one of {', '.join(DEPRECIATION_METHODS)}")
    category = AssetCategory(**body.model_dump())
    ctx.db.add(category)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "asset_category", category.id, f"Created asset category {category.name}")
    ctx.db.commit()
    return category


@router.put("/asset-categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: int, body: CategoryIn, ctx: Ctx = Depends(require("assets:write"))):
    category = ctx.db.get(AssetCategory, category_id)
    if category is None:
        raise NotFound("Category not found")
    if body.method not in DEPRECIATION_METHODS:
        raise Invalid(f"Method must be one of {', '.join(DEPRECIATION_METHODS)}")
    for key, value in body.model_dump().items():
        setattr(category, key, value)
    record(ctx.db, ctx.actor, "update", "asset_category", category.id, f"Updated asset category {category.name}")
    ctx.db.commit()
    return category


@router.get("/assets", response_model=list[AssetOut])
def list_assets(ctx: Ctx = Depends(require("assets:read")), include_disposed: bool = True):
    query = select(FixedAsset).order_by(FixedAsset.asset_number)
    if not include_disposed:
        query = query.where(FixedAsset.status == "ACTIVE")
    return [asset_out(ctx.db, a) for a in ctx.db.execute(query).scalars()]


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: int, ctx: Ctx = Depends(require("assets:read"))):
    asset = ctx.db.get(FixedAsset, asset_id)
    if asset is None:
        raise NotFound("Asset not found")
    return asset_out(ctx.db, asset)


@router.get("/assets/{asset_id}/depreciation")
def asset_depreciation(asset_id: int, ctx: Ctx = Depends(require("assets:read"))):
    return [{"period_end": e.period_end, "amount": e.amount, "run_id": e.run_id} for e in ctx.db.execute(
        select(DepreciationEntry).where(DepreciationEntry.asset_id == asset_id).order_by(DepreciationEntry.period_end)).scalars()]


@router.post("/assets", response_model=AssetOut, status_code=201)
def create_asset(body: AssetIn, ctx: Ctx = Depends(require("assets:write"))):
    if body.method and body.method not in DEPRECIATION_METHODS:
        raise Invalid(f"Method must be one of {', '.join(DEPRECIATION_METHODS)}")
    asset = assets.create_asset(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return asset_out(ctx.db, asset)


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def update_asset(asset_id: int, body: AssetUpdate, ctx: Ctx = Depends(require("assets:write"))):
    asset = assets.update_asset(ctx.db, ctx.actor, asset_id, body)
    ctx.db.commit()
    return asset_out(ctx.db, asset)


@router.post("/assets/{asset_id}/dispose", response_model=AssetOut)
def dispose(asset_id: int, body: DisposeIn, ctx: Ctx = Depends(require("assets:post"))):
    asset = assets.dispose(ctx.db, ctx.actor, asset_id, body.disposal_date, body.proceeds, body.notes)
    ctx.db.commit()
    return asset_out(ctx.db, asset)


@router.get("/depreciation/preview")
def depreciation_preview(year: int, month: int, ctx: Ctx = Depends(require("assets:read"))):
    rows = assets.preview(ctx.db, year, month)
    return {"rows": rows, "total": sum((r["amount"] for r in rows), Decimal(0))}


@router.post("/depreciation/run")
def depreciation_run(body: RunIn, ctx: Ctx = Depends(require("assets:post"))):
    run = assets.run_depreciation(ctx.db, ctx.actor, body.year, body.month)
    ctx.db.commit()
    return {"id": run.id, "period_end": run.period_end, "total": run.total, "gl_transaction_id": run.gl_transaction_id}


@router.get("/depreciation/runs")
def depreciation_runs(ctx: Ctx = Depends(require("assets:read"))):
    return [{"id": r.id, "period_end": r.period_end, "total": r.total, "is_disposal": r.is_disposal,
             "gl_transaction_id": r.gl_transaction_id, "created_at": r.created_at}
            for r in ctx.db.execute(select(DepreciationRun).order_by(DepreciationRun.id.desc()).limit(120)).scalars()]


@router.get("/assets-tax-schedule")
def tax_schedule(fiscal_year_id: int, ctx: Ctx = Depends(require("assets:read"))):
    year = ctx.db.get(FiscalYear, fiscal_year_id)
    if year is None:
        raise NotFound("Financial year not found")
    return assets.tax_schedule(ctx.db, year)


__all__ = ["router", "datetime"]
