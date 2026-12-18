from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import Money, ScaledDecimal, UTCDateTime, utcnow

LOAN_TXN_KINDS = ("DRAWDOWN", "REPAYMENT", "INTEREST", "FEE", "ADJUSTMENT")


class Loan(Base, Timestamps):
    """Money borrowed (PAYABLE: bank loans, director loans) or lent (RECEIVABLE)."""

    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    direction: Mapped[str] = mapped_column(String(10), default="PAYABLE")
    lender: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    interest_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    principal: Mapped[Decimal] = mapped_column(Money())
    interest_rate: Mapped[Decimal] = mapped_column(ScaledDecimal(4))  # % per year
    start_date: Mapped[date] = mapped_column(Date)
    term_months: Mapped[int] = mapped_column(Integer)
    repayment_amount: Mapped[Decimal | None] = mapped_column(Money())
    is_connected_party: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    notes: Mapped[str | None] = mapped_column(Text)


class LoanTransaction(Base):
    __tablename__ = "loan_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"), index=True)
    txn_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(12))
    amount: Mapped[Decimal] = mapped_column(Money())
    interest_portion: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    principal_portion: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    reference: Mapped[str | None] = mapped_column(String(60))
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


__all__ = ["Loan", "LoanTransaction", "LOAN_TXN_KINDS"]
