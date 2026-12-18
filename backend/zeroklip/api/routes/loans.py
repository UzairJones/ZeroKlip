"""Loans payable and receivable."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import LongText, Model, MoneyIn, Name, PercentIn, PositiveMoney
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import NotFound
from zeroklip.models import Loan, LoanTransaction
from zeroklip.services import loans
from zeroklip.services.audit import record

router = APIRouter(tags=["loans"])


class LoanIn(BaseModel):
    name: Name
    direction: str = Field(default="PAYABLE", pattern="^(PAYABLE|RECEIVABLE)$")
    lender: Name
    account_id: int | None = None
    interest_account_id: int | None = None
    bank_account_id: int | None = None
    principal: PositiveMoney
    interest_rate: PercentIn
    start_date: date
    term_months: int = Field(ge=1, le=600)
    repayment_amount: PositiveMoney | None = None
    is_connected_party: bool = False
    notes: LongText | None = None


class LoanUpdate(BaseModel):
    name: Name | None = None
    lender: Name | None = None
    bank_account_id: int | None = None
    interest_rate: PercentIn | None = None
    term_months: int | None = Field(default=None, ge=1, le=600)
    repayment_amount: PositiveMoney | None = None
    is_connected_party: bool | None = None
    notes: LongText | None = None
    status: str | None = Field(default=None, pattern="^(ACTIVE|SETTLED)$")


class LoanOut(Model):
    id: int
    name: str
    direction: str
    lender: str
    account_id: int
    interest_account_id: int
    bank_account_id: int | None
    principal: Decimal
    interest_rate: Decimal
    start_date: date
    term_months: int
    repayment_amount: Decimal | None
    is_connected_party: bool
    status: str
    notes: str | None
    balance: Decimal = Decimal(0)
    current_portion: Decimal = Decimal(0)
    instalment: Decimal | None = None


class TxnIn(BaseModel):
    kind: str = Field(pattern="^(DRAWDOWN|REPAYMENT|INTEREST|FEE)$")
    txn_date: date
    amount: PositiveMoney
    interest_portion: MoneyIn | None = Field(default=None, ge=0)
    bank_account_id: int | None = None
    reference: str | None = Field(default=None, max_length=60)


class TxnOut(Model):
    id: int
    txn_date: date
    kind: str
    amount: Decimal
    interest_portion: Decimal
    principal_portion: Decimal
    bank_account_id: int | None
    reference: str | None
    gl_transaction_id: int | None
    created_at: datetime


def loan_out(db, loan: Loan) -> LoanOut:
    out = LoanOut.model_validate(loan)
    today = date.today()
    out.balance = loans.balance(db, loan, today)
    out.current_portion = loans.current_portion(db, loan, today) if loan.status == "ACTIVE" else Decimal(0)
    out.instalment = loan.repayment_amount or loans.instalment(loan.principal, loan.interest_rate, loan.term_months)
    return out


@router.get("/loans", response_model=list[LoanOut])
def list_loans(ctx: Ctx = Depends(require("loans:read"))):
    return [loan_out(ctx.db, l) for l in ctx.db.execute(select(Loan).order_by(Loan.status, Loan.name)).scalars()]


@router.get("/loans/{loan_id}", response_model=LoanOut)
def get_loan(loan_id: int, ctx: Ctx = Depends(require("loans:read"))):
    loan = ctx.db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    return loan_out(ctx.db, loan)


@router.post("/loans", response_model=LoanOut, status_code=201)
def create_loan(body: LoanIn, ctx: Ctx = Depends(require("loans:write"))):
    loan = loans.create_loan(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return loan_out(ctx.db, loan)


@router.patch("/loans/{loan_id}", response_model=LoanOut)
def update_loan(loan_id: int, body: LoanUpdate, ctx: Ctx = Depends(require("loans:write"))):
    loan = ctx.db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    values = body.model_dump(exclude_unset=True)
    for key, value in values.items():
        setattr(loan, key, value)
    record(ctx.db, ctx.actor, "update", "loan", loan.id, f"Updated loan {loan.name}", {"changed": sorted(values)})
    ctx.db.commit()
    return loan_out(ctx.db, loan)


@router.get("/loans/{loan_id}/schedule")
def loan_schedule(loan_id: int, ctx: Ctx = Depends(require("loans:read"))):
    loan = ctx.db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    return loans.schedule(loan.principal, loan.interest_rate, loan.term_months, loan.start_date, loan.repayment_amount)


@router.get("/loans/{loan_id}/transactions", response_model=list[TxnOut])
def loan_transactions(loan_id: int, ctx: Ctx = Depends(require("loans:read"))):
    return ctx.db.execute(select(LoanTransaction).where(LoanTransaction.loan_id == loan_id)
                          .order_by(LoanTransaction.txn_date, LoanTransaction.id)).scalars().all()


@router.post("/loans/{loan_id}/transactions", response_model=TxnOut, status_code=201)
def add_transaction(loan_id: int, body: TxnIn, ctx: Ctx = Depends(require("loans:post"))):
    txn = loans.record_transaction(ctx.db, ctx.actor, loan_id, body)
    ctx.db.commit()
    return txn


@router.get("/loans/{loan_id}/suggested-interest")
def suggested_interest(loan_id: int, date_from: date, date_to: date, ctx: Ctx = Depends(require("loans:read"))):
    loan = ctx.db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    return {"interest": loans.suggested_interest(ctx.db, loan, date_from, date_to)}
