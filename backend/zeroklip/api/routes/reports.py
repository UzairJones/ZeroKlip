"""Report catalogue: /reports/{key}?...&format=csv"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query

from zeroklip.api.common import csv_response
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Invalid, NotFound
from zeroklip.services import periods, reports

router = APIRouter(prefix="/reports", tags=["reports"])

CATALOGUE = [
    {"key": "trial-balance", "group": "Financial statements", "title": "Trial balance", "params": ["as_at"]},
    {"key": "income-statement", "group": "Financial statements", "title": "Income statement (profit and loss)",
     "params": ["date_from", "date_to", "compare", "cost_centre_id"]},
    {"key": "balance-sheet", "group": "Financial statements", "title": "Balance sheet", "params": ["as_at", "compare_as_at"]},
    {"key": "cash-flow", "group": "Financial statements", "title": "Cash flow statement", "params": ["date_from", "date_to"]},
    {"key": "general-ledger", "group": "Ledger", "title": "General ledger detail", "params": ["date_from", "date_to", "account_id"]},
    {"key": "aged-receivables", "group": "Customers and suppliers", "title": "Aged receivables (debtors)", "params": ["as_at"]},
    {"key": "aged-payables", "group": "Customers and suppliers", "title": "Aged payables (creditors)", "params": ["as_at"]},
    {"key": "sales-by-customer", "group": "Sales and purchases", "title": "Sales by customer", "params": ["date_from", "date_to"]},
    {"key": "sales-by-item", "group": "Sales and purchases", "title": "Sales by item", "params": ["date_from", "date_to"]},
    {"key": "sales-by-month", "group": "Sales and purchases", "title": "Sales by month", "params": ["date_from", "date_to"]},
    {"key": "purchases-by-supplier", "group": "Sales and purchases", "title": "Purchases by supplier", "params": ["date_from", "date_to"]},
    {"key": "expense-analysis", "group": "Management", "title": "Expense analysis (12 months)", "params": ["as_at"]},
    {"key": "budget-vs-actual", "group": "Management", "title": "Budget vs actual", "params": ["budget_id", "period_from", "period_to"]},
    {"key": "asset-register", "group": "Registers", "title": "Fixed asset register", "params": ["as_at"]},
    {"key": "stock-valuation", "group": "Registers", "title": "Stock valuation", "params": []},
    {"key": "loans", "group": "Registers", "title": "Loans and borrowings", "params": ["as_at"]},
]


def _year_bounds(ctx: Ctx, day: date) -> tuple[date, date]:
    year = periods.year_for(ctx.db, day)
    if year:
        return year.start_date, min(year.end_date, day)
    return date(day.year, 1, 1), day


@router.get("")
def catalogue(ctx: Ctx = Depends(require("reports:read"))):
    return CATALOGUE


@router.get("/{key}")
def run_report(
    key: str,
    ctx: Ctx = Depends(require("reports:read")),
    as_at: date | None = None,
    compare_as_at: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    compare: bool = False,
    cost_centre_id: int | None = None,
    account_id: int | None = None,
    budget_id: int | None = None,
    period_from: int = Query(default=1, ge=1, le=12),
    period_to: int = Query(default=12, ge=1, le=12),
    format: str | None = Query(default=None, pattern="^(csv)$"),
):
    today = date.today()
    as_at = as_at or today
    default_from, default_to = _year_bounds(ctx, today)
    start = date_from or default_from
    end = date_to or default_to
    if start > end:
        raise Invalid("The start date is after the end date")
    db = ctx.db
    if key == "trial-balance":
        result = reports.trial_balance(db, as_at)
    elif key == "income-statement":
        compare_start = compare_end = None
        if compare:
            length = (end - start).days
            compare_end = start - timedelta(days=1)
            compare_start = compare_end - timedelta(days=length)
        result = reports.income_statement(db, start, end, compare_start, compare_end, cost_centre_id)
    elif key == "balance-sheet":
        result = reports.balance_sheet(db, as_at, compare_as_at)
    elif key == "cash-flow":
        result = reports.cash_flow(db, start, end)
    elif key == "general-ledger":
        if account_id is None and (end - start).days > 400:
            raise Invalid("Choose an account, or a period of at most a year")
        result = reports.general_ledger(db, start, end, account_id)
    elif key == "aged-receivables":
        result = reports.ageing(db, "customer", as_at)
    elif key == "aged-payables":
        result = reports.ageing(db, "supplier", as_at)
    elif key in ("sales-by-customer", "sales-by-item", "sales-by-month"):
        result = reports.sales_analysis(db, start, end, key.split("-by-")[1])
    elif key == "purchases-by-supplier":
        result = reports.sales_analysis(db, start, end, "supplier", purchases=True)
    elif key == "expense-analysis":
        result = reports.expense_trend(db, as_at)
    elif key == "budget-vs-actual":
        if budget_id is None:
            raise Invalid("Choose a budget")
        result = reports.budget_vs_actual(db, budget_id, period_from, period_to)
    elif key == "asset-register":
        result = reports.asset_register(db, as_at)
    elif key == "stock-valuation":
        result = reports.stock_valuation(db)
    elif key == "loans":
        result = reports.loan_summary(db, as_at)
    else:
        raise NotFound("Unknown report")
    if format == "csv":
        keys = [c["key"] for c in result["columns"]]
        rows = [["  " * r.get("indent", 0) + str(r["cells"].get(keys[0]) or "")] + [r["cells"].get(k) for k in keys[1:]]
                for r in result["rows"]]
        return csv_response(f"{key}-{today.isoformat()}.csv", [c["label"] for c in result["columns"]], rows)
    return result
