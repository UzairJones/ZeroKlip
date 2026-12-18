"""Financial years and periods (12 monthly periods per year, like Pastel).

Posting is only allowed into a period that exists, is not locked, and whose
year is not closed. Retained earnings are worked out from the ledger (prior
years' profit), so closing a year locks it rather than posting closing entries.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import FiscalYear, Period
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company


def month_end(year: int, month: int) -> date:
    return date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)


def year_bounds(day: date, year_end_month: int) -> tuple[date, date]:
    end_year = day.year + 1 if day.month > year_end_month else day.year
    end = month_end(end_year, year_end_month)
    start_month = year_end_month % 12 + 1
    start_year = end_year - 1 if year_end_month != 12 else end_year
    return date(start_year, start_month, 1), end


def create_year(db: Session, start: date, year_end_month: int) -> FiscalYear:
    start, end = year_bounds(start, year_end_month)
    existing = db.execute(select(FiscalYear).where(FiscalYear.start_date == start)).scalar_one_or_none()
    if existing:
        return existing
    overlap = db.execute(
        select(FiscalYear).where(FiscalYear.start_date <= end, FiscalYear.end_date >= start)
    ).scalar_one_or_none()
    if overlap:
        raise Conflict(f"Financial year {overlap.name} overlaps {start} - {end}")
    year = FiscalYear(name=f"FY{end.year}", start_date=start, end_date=end)
    db.add(year)
    db.flush()
    y, m = start.year, start.month
    for number in range(1, 13):
        db.add(Period(fiscal_year_id=year.id, number=number, start_date=date(y, m, 1), end_date=month_end(y, m)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    db.flush()
    return year


def ensure_year_for(db: Session, day: date) -> FiscalYear:
    company = get_company(db)
    return create_year(db, day, company.financial_year_end_month)


def year_for(db: Session, day: date) -> FiscalYear | None:
    return db.execute(
        select(FiscalYear).where(FiscalYear.start_date <= day, FiscalYear.end_date >= day)
    ).scalar_one_or_none()


def period_for(db: Session, day: date) -> Period | None:
    return db.execute(
        select(Period).where(Period.start_date <= day, Period.end_date >= day)
    ).scalar_one_or_none()


def assert_postable(db: Session, day: date) -> Period:
    period = period_for(db, day)
    if period is None:
        raise Invalid(
            f"There is no financial period for {day.isoformat()}. "
            "Create the financial year under Accounting > Periods & year-end first."
        )
    if period.fiscal_year.is_closed:
        raise Invalid(f"{period.fiscal_year.name} is closed; {day.isoformat()} cannot be posted to")
    if period.is_locked:
        raise Invalid(
            f"Period {period.number} of {period.fiscal_year.name} "
            f"({period.start_date:%b %Y}) is locked; choose a date in an open period"
        )
    return period


def set_locked(db: Session, actor: Actor, period_id: int, locked: bool) -> Period:
    period = db.get(Period, period_id)
    if period is None:
        raise NotFound("Period not found")
    if period.fiscal_year.is_closed and not locked:
        raise Conflict("The year is closed; re-open the year first")
    period.is_locked = locked
    record(db, actor, "lock" if locked else "unlock", "period", period.id,
           f"{'Locked' if locked else 'Unlocked'} {period.fiscal_year.name} period {period.number}")
    return period


def lock_through(db: Session, actor: Actor, through: date) -> int:
    count = 0
    for period in db.execute(select(Period).where(Period.end_date <= through, Period.is_locked.is_(False))).scalars():
        period.is_locked = True
        count += 1
    record(db, actor, "lock", "period", None, f"Locked all periods up to {through.isoformat()}",
           {"periods": count})
    return count


def close_year(db: Session, actor: Actor, year_id: int) -> FiscalYear:
    year = db.get(FiscalYear, year_id)
    if year is None:
        raise NotFound("Financial year not found")
    if year.is_closed:
        raise Conflict(f"{year.name} is already closed")
    earlier_open = db.execute(
        select(FiscalYear).where(FiscalYear.end_date < year.start_date, FiscalYear.is_closed.is_(False))
    ).scalars().first()
    if earlier_open:
        raise Conflict(f"Close {earlier_open.name} first (years close in order)")
    for period in year.periods:
        period.is_locked = True
    year.is_closed = True
    year.closed_at = utcnow()
    year.closed_by_id = actor.user_id
    company = get_company(db)
    create_year(db, year.end_date + timedelta(days=1), company.financial_year_end_month)
    record(db, actor, "close", "fiscal_year", year.id, f"Closed financial year {year.name}")
    return year


def reopen_year(db: Session, actor: Actor, year_id: int) -> FiscalYear:
    year = db.get(FiscalYear, year_id)
    if year is None:
        raise NotFound("Financial year not found")
    later_closed = db.execute(
        select(FiscalYear).where(FiscalYear.start_date > year.end_date, FiscalYear.is_closed.is_(True))
    ).scalars().first()
    if later_closed:
        raise Conflict(f"Re-open {later_closed.name} first")
    year.is_closed = False
    year.closed_at = None
    record(db, actor, "reopen", "fiscal_year", year.id, f"Re-opened financial year {year.name} (periods stay locked)")
    return year
