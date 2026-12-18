"""Fixed asset register, monthly depreciation, disposals and the SARS wear-and-tear schedule.

Accounting depreciation (IFRS for SMEs s17) is posted monthly: straight-line
((cost - residual) / useful life) or reducing balance (net book value x rate),
pro-rated by days in the first and the disposal month.

Tax allowances (s11(e) wear and tear) follow SARS Interpretation Note 47
write-off periods, apportioned by months of use in the year; items costing
less than R7 000 are written off in full in the year of acquisition.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import AssetCategory, DepreciationEntry, DepreciationRun, FiscalYear, FixedAsset
from zeroklip.money import ZERO, money
from zeroklip.sa.tax_tables import SMALL_ITEM_WRITE_OFF
from zeroklip.services import numbering, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import system_account
from zeroklip.services.periods import month_end


def accumulated(db: Session, asset: FixedAsset, through: date | None = None) -> Decimal:
    query = select(func.sum(DepreciationEntry.amount)).where(DepreciationEntry.asset_id == asset.id)
    if through is not None:
        query = query.where(DepreciationEntry.period_end <= through)
    return (asset.opening_accumulated or ZERO) + (db.execute(query).scalar() or ZERO)


def last_entry(db: Session, asset: FixedAsset) -> date | None:
    return db.execute(select(func.max(DepreciationEntry.period_end)).where(DepreciationEntry.asset_id == asset.id)).scalar()


def month_amount(asset: FixedAsset, period_start: date, period_end: date, accumulated_before: Decimal,
                 until: date | None = None) -> Decimal:
    if asset.method == "NONE":
        return ZERO
    first = max(asset.depreciation_start_date, period_start)
    last = min(period_end, until or period_end)
    if last < first:
        return ZERO
    depreciable = asset.cost - (asset.residual_value or ZERO)
    remaining = depreciable - accumulated_before
    if remaining <= 0:
        return ZERO
    fraction = Decimal((last - first).days + 1) / Decimal((period_end - period_start).days + 1)
    if asset.method == "REDUCING_BALANCE":
        rate = asset.reducing_rate or ZERO
        monthly = (asset.cost - accumulated_before) * rate / Decimal(100) / Decimal(12)
    else:
        monthly = depreciable / Decimal(max(asset.useful_life_months, 1))
    return min(money(monthly * fraction), remaining)


def _months(first: date, last: date):
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        yield date(y, m, 1), month_end(y, m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def pending_for(db: Session, asset: FixedAsset, through: date, until: date | None = None) -> list[tuple[date, Decimal]]:
    """[(period_end, amount)] for months not yet depreciated, up to `through`."""
    done = last_entry(db, asset)
    start = (done + timedelta(days=1)) if done else asset.depreciation_start_date.replace(day=1)
    running = accumulated(db, asset)
    result = []
    for period_start, period_end in _months(start, through):
        amount = month_amount(asset, period_start, period_end, running, until)
        if amount > 0:
            result.append((period_end, amount))
            running += amount
    return result


def _post_run(db: Session, actor: Actor, period_end: date, rows: list[tuple[FixedAsset, date, Decimal]],
              disposal: bool) -> DepreciationRun:
    run = DepreciationRun(period_end=period_end, total=sum((r[2] for r in rows), ZERO), is_disposal=disposal,
                          created_by_id=actor.user_id)
    db.add(run)
    db.flush()
    by_category: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for asset, entry_end, amount in rows:
        db.add(DepreciationEntry(run_id=run.id, asset_id=asset.id, period_end=entry_end, amount=amount))
        by_category[asset.category_id] += amount
    draft = posting.Draft()
    for category_id, amount in by_category.items():
        category = db.get(AssetCategory, category_id)
        draft.debit(category.expense_account_id, amount, description=f"Depreciation: {category.name}")
        draft.credit(category.accumulated_account_id, amount, description=f"Depreciation: {category.name}")
    txn = posting.post(db, actor, txn_date=period_end, source_type="depreciation", source_id=run.id,
                       description=f"Depreciation to {period_end.isoformat()}", lines=draft.lines,
                       reference=f"DEP-{period_end:%Y%m}")
    run.gl_transaction_id = txn.id
    db.flush()
    return run


def preview(db: Session, year: int, month: int) -> list[dict]:
    through = month_end(year, month)
    rows = []
    for asset in db.execute(select(FixedAsset).where(FixedAsset.status == "ACTIVE",
                                                     FixedAsset.depreciation_start_date <= through)
                            .order_by(FixedAsset.asset_number)).scalars():
        pending = pending_for(db, asset, through)
        if pending:
            rows.append({"asset_id": asset.id, "asset_number": asset.asset_number, "name": asset.name,
                         "months": len(pending), "amount": sum((p[1] for p in pending), ZERO)})
    return rows


def run_depreciation(db: Session, actor: Actor, year: int, month: int) -> DepreciationRun:
    through = month_end(year, month)
    rows = []
    for asset in db.execute(select(FixedAsset).where(FixedAsset.status == "ACTIVE",
                                                     FixedAsset.depreciation_start_date <= through)).scalars():
        for period_end, amount in pending_for(db, asset, through):
            rows.append((asset, period_end, amount))
    if not rows:
        raise Conflict(f"Nothing to depreciate up to {through.isoformat()} (already run, or no active assets)")
    run = _post_run(db, actor, through, rows, disposal=False)
    record(db, actor, "post", "depreciation_run", run.id, f"Ran depreciation to {through.isoformat()}: {run.total}")
    return run


def create_asset(db: Session, actor: Actor, data) -> FixedAsset:
    category = db.get(AssetCategory, data.category_id)
    if category is None or not category.is_active:
        raise Invalid("Choose an active asset category")
    if data.cost <= 0:
        raise Invalid("Cost must be more than zero")
    if (data.residual_value or ZERO) >= data.cost:
        raise Invalid("Residual value must be less than cost")
    method = data.method or category.method
    asset = FixedAsset(
        asset_number=data.asset_number or numbering.next_number(db, "ASSET"), name=data.name,
        description=data.description, category_id=category.id, serial_number=data.serial_number,
        location=data.location, acquisition_date=data.acquisition_date, cost=money(data.cost),
        residual_value=money(data.residual_value or ZERO), method=method,
        useful_life_months=data.useful_life_months or category.useful_life_months,
        reducing_rate=data.reducing_rate if data.reducing_rate is not None else category.reducing_rate,
        depreciation_start_date=data.depreciation_start_date or data.acquisition_date,
        opening_accumulated=money(data.opening_accumulated or ZERO),
        tax_write_off_years=data.tax_write_off_years or category.tax_write_off_years,
        tax_opening_allowances=money(data.tax_opening_allowances or ZERO),
        supplier_document_id=data.supplier_document_id, notes=data.notes,
    )
    if method == "REDUCING_BALANCE" and not asset.reducing_rate:
        raise Invalid("Enter the reducing-balance rate (% per year)")
    db.add(asset)
    db.flush()
    record(db, actor, "create", "asset", asset.id, f"Added asset {asset.asset_number} {asset.name} (cost {asset.cost})")
    return asset


def update_asset(db: Session, actor: Actor, asset_id: int, data) -> FixedAsset:
    asset = db.get(FixedAsset, asset_id)
    if asset is None:
        raise NotFound("Asset not found")
    values = data.model_dump(exclude_unset=True)
    depreciated = last_entry(db, asset) is not None
    locked = {"cost", "acquisition_date", "category_id", "opening_accumulated", "depreciation_start_date"}
    if depreciated and locked & {k for k, v in values.items() if getattr(asset, k) != v}:
        raise Conflict("Depreciation has been posted: cost, dates, category and opening depreciation are fixed. "
                       "Use a journal for corrections.")
    if asset.status != "ACTIVE":
        raise Conflict("Disposed assets cannot be changed")
    for key, value in values.items():
        setattr(asset, key, value)
    record(db, actor, "update", "asset", asset.id, f"Updated asset {asset.asset_number}", {"changed": sorted(values)})
    return asset


def dispose(db: Session, actor: Actor, asset_id: int, on: date, proceeds: Decimal | None, notes: str | None) -> FixedAsset:
    """Depreciate to the disposal date, then remove cost and accumulated depreciation.

    The net book value goes to 'Profit/(loss) on disposal'; capture the sale itself as an
    invoice (VAT code SC15, field 1A) to the same account so it shows the profit or loss.
    """
    asset = db.get(FixedAsset, asset_id)
    if asset is None:
        raise NotFound("Asset not found")
    if asset.status != "ACTIVE":
        raise Conflict("This asset is already disposed of")
    if on < asset.acquisition_date:
        raise Invalid("The disposal date is before the acquisition date")
    pending = pending_for(db, asset, month_end(on.year, on.month), until=on)
    if pending:
        _post_run(db, actor, month_end(on.year, on.month), [(asset, end, amount) for end, amount in pending],
                  disposal=True)
    total_accumulated = accumulated(db, asset)
    book_value = asset.cost - total_accumulated
    category = db.get(AssetCategory, asset.category_id)
    disposal_account = system_account(db, "ASSET_DISPOSAL").id
    draft = posting.Draft()
    draft.debit(category.accumulated_account_id, total_accumulated, description=f"Disposal {asset.asset_number}")
    draft.debit(disposal_account, book_value, description=f"Book value of {asset.asset_number} disposed")
    draft.credit(category.asset_account_id, asset.cost, description=f"Disposal {asset.asset_number}")
    txn = posting.post(db, actor, txn_date=on, source_type="asset_disposal", source_id=asset.id,
                       description=f"Disposal of asset {asset.asset_number}", lines=draft.lines,
                       reference=asset.asset_number)
    asset.status = "DISPOSED"
    asset.disposal_date = on
    asset.disposal_proceeds = money(proceeds) if proceeds is not None else None
    asset.disposal_gl_transaction_id = txn.id
    if notes:
        asset.notes = ((asset.notes or "") + f"\nDisposal: {notes}").strip()
    record(db, actor, "dispose", "asset", asset.id, f"Disposed of {asset.asset_number} (book value {book_value})")
    return asset


def _months_in_use(start: date, end: date, acquired: date, disposed: date | None) -> int:
    first = max(start, acquired)
    last = min(end, disposed) if disposed else end
    if last < first:
        return 0
    return (last.year - first.year) * 12 + last.month - first.month + 1


def tax_schedule(db: Session, year: FiscalYear) -> dict:
    """s11(e) wear-and-tear allowances for a year of assessment (= the financial year)."""
    years = db.execute(select(FiscalYear).where(FiscalYear.end_date <= year.end_date)
                       .order_by(FiscalYear.start_date)).scalars().all()
    rows = []
    totals = defaultdict(lambda: ZERO)
    for asset in db.execute(select(FixedAsset).where(FixedAsset.acquisition_date <= year.end_date)
                            .order_by(FixedAsset.asset_number)).scalars():
        if asset.disposal_date and asset.disposal_date < year.start_date:
            continue
        write_off = asset.tax_write_off_years
        small = asset.cost < SMALL_ITEM_WRITE_OFF
        claimed_before = asset.tax_opening_allowances or ZERO
        allowance = ZERO
        for fy in years:
            if fy.end_date < asset.acquisition_date:
                continue
            remaining = max(asset.cost - claimed_before, ZERO)
            if small:
                amount = remaining if fy.start_date <= asset.acquisition_date <= fy.end_date else ZERO
            elif write_off:
                months = _months_in_use(fy.start_date, fy.end_date, asset.acquisition_date, asset.disposal_date)
                amount = min(money(asset.cost / Decimal(write_off) * Decimal(months) / Decimal(12)), remaining)
            else:
                amount = ZERO
            if fy.id == year.id:
                allowance = amount
                break
            claimed_before += amount
        opening_tax_value = max(asset.cost - claimed_before, ZERO)
        closing_tax_value = opening_tax_value - allowance
        accounting_dep = db.execute(select(func.sum(DepreciationEntry.amount)).where(
            DepreciationEntry.asset_id == asset.id, DepreciationEntry.period_end >= year.start_date,
            DepreciationEntry.period_end <= year.end_date)).scalar() or ZERO
        book_value = asset.cost - accumulated(db, asset, year.end_date)
        recoupment = ZERO
        scrapping = ZERO
        if asset.disposal_date and year.start_date <= asset.disposal_date <= year.end_date:
            proceeds = asset.disposal_proceeds or ZERO
            difference = proceeds - closing_tax_value
            if difference > 0:
                recoupment = min(difference, asset.cost - closing_tax_value)
            else:
                scrapping = -difference
            closing_tax_value = ZERO
            book_value = ZERO
        rows.append({
            "asset_id": asset.id, "asset_number": asset.asset_number, "name": asset.name,
            "acquisition_date": asset.acquisition_date, "cost": asset.cost,
            "write_off_years": write_off, "small_item": small, "opening_tax_value": opening_tax_value,
            "allowance": allowance, "closing_tax_value": closing_tax_value, "accounting_depreciation": accounting_dep,
            "book_value": book_value, "temporary_difference": book_value - closing_tax_value,
            "recoupment": recoupment, "scrapping_allowance": scrapping,
        })
        for key in ("allowance", "accounting_depreciation", "recoupment", "scrapping_allowance"):
            totals[key] += rows[-1][key]
    return {"year": year.name, "rows": rows, "totals": dict(totals)}
