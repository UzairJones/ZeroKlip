"""Budgets per account per period (budget vs actual is under reports)."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import MoneyIn, Model
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Invalid, NotFound
from zeroklip.models import Account, Budget, BudgetLine, FiscalYear
from zeroklip.money import money
from zeroklip.services.audit import record

router = APIRouter(tags=["budgets"])


class BudgetIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    fiscal_year_id: int
    notes: str | None = Field(default=None, max_length=2000)


class BudgetOut(Model):
    id: int
    name: str
    fiscal_year_id: int
    notes: str | None


class GridRow(BaseModel):
    account_id: int
    amounts: list[MoneyIn] = Field(min_length=12, max_length=12)


class GridIn(BaseModel):
    rows: list[GridRow] = Field(max_length=1000)


@router.get("/budgets", response_model=list[BudgetOut])
def list_budgets(ctx: Ctx = Depends(require("budgets:read"))):
    return ctx.db.execute(select(Budget).order_by(Budget.id.desc())).scalars().all()


@router.post("/budgets", response_model=BudgetOut, status_code=201)
def create_budget(body: BudgetIn, ctx: Ctx = Depends(require("budgets:write"))):
    if ctx.db.get(FiscalYear, body.fiscal_year_id) is None:
        raise NotFound("Financial year not found")
    budget = Budget(**body.model_dump())
    ctx.db.add(budget)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "budget", budget.id, f"Created budget {budget.name}")
    ctx.db.commit()
    return budget


@router.put("/budgets/{budget_id}", response_model=BudgetOut)
def update_budget(budget_id: int, body: BudgetIn, ctx: Ctx = Depends(require("budgets:write"))):
    budget = ctx.db.get(Budget, budget_id)
    if budget is None:
        raise NotFound("Budget not found")
    budget.name, budget.notes = body.name, body.notes
    ctx.db.commit()
    return budget


@router.delete("/budgets/{budget_id}", status_code=204)
def delete_budget(budget_id: int, ctx: Ctx = Depends(require("budgets:write"))):
    budget = ctx.db.get(Budget, budget_id)
    if budget is None:
        raise NotFound("Budget not found")
    record(ctx.db, ctx.actor, "delete", "budget", budget.id, f"Deleted budget {budget.name}")
    ctx.db.delete(budget)
    ctx.db.commit()


@router.get("/budgets/{budget_id}/grid")
def get_grid(budget_id: int, ctx: Ctx = Depends(require("budgets:read"))):
    budget = ctx.db.get(Budget, budget_id)
    if budget is None:
        raise NotFound("Budget not found")
    year = ctx.db.get(FiscalYear, budget.fiscal_year_id)
    grid: dict[int, list[Decimal]] = {}
    for line in ctx.db.execute(select(BudgetLine).where(BudgetLine.budget_id == budget.id)).scalars():
        grid.setdefault(line.account_id, [Decimal("0.00")] * 12)[line.period_number - 1] = line.amount
    return {"budget": BudgetOut.model_validate(budget), "periods": [
        {"number": p.number, "start": p.start_date, "end": p.end_date} for p in year.periods],
        "rows": [{"account_id": k, "amounts": v} for k, v in grid.items()]}


@router.put("/budgets/{budget_id}/grid")
def save_grid(budget_id: int, body: GridIn, ctx: Ctx = Depends(require("budgets:write"))):
    budget = ctx.db.get(Budget, budget_id)
    if budget is None:
        raise NotFound("Budget not found")
    for existing in ctx.db.execute(select(BudgetLine).where(BudgetLine.budget_id == budget.id)).scalars():
        ctx.db.delete(existing)
    ctx.db.flush()
    for row in body.rows:
        account = ctx.db.get(Account, row.account_id)
        if account is None or account.account_type not in ("INCOME", "EXPENSE"):
            raise Invalid("Budgets are for income and expense accounts")
        for index, amount in enumerate(row.amounts, start=1):
            if amount:
                ctx.db.add(BudgetLine(budget_id=budget.id, account_id=row.account_id, period_number=index,
                                      amount=money(amount)))
    record(ctx.db, ctx.actor, "update", "budget", budget.id, f"Saved budget {budget.name} ({len(body.rows)} accounts)")
    ctx.db.commit()
    return {"saved": len(body.rows)}
