from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import Money, Rate, ScaledDecimal, UTCDateTime, utcnow

# Account types and the reporting sub-types under each (drives the financial statements).
ACCOUNT_TYPES = ("ASSET", "LIABILITY", "EQUITY", "INCOME", "EXPENSE")
SUB_TYPES = {
    "ASSET": ("BANK", "RECEIVABLE", "INVENTORY", "CURRENT_ASSET", "TAX_ASSET", "LOAN_RECEIVABLE",
              "FIXED_ASSET", "ACCUMULATED_DEPRECIATION", "NON_CURRENT_ASSET"),
    "LIABILITY": ("PAYABLE", "CREDIT_CARD", "CURRENT_LIABILITY", "PAYROLL_LIABILITY", "VAT",
                  "TAX_LIABILITY", "NON_CURRENT_LIABILITY"),
    "EQUITY": ("SHARE_CAPITAL", "RETAINED_EARNINGS", "OTHER_EQUITY", "DIVIDENDS"),
    "INCOME": ("SALES", "OTHER_INCOME"),
    "EXPENSE": ("COST_OF_SALES", "OPERATING_EXPENSE", "DEPRECIATION", "FINANCE_COST", "INCOME_TAX"),
}
DEBIT_NORMAL = {"ASSET", "EXPENSE"}


class FiscalYear(Base):
    __tablename__ = "fiscal_years"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20), unique=True)
    start_date: Mapped[date] = mapped_column(Date, unique=True)
    end_date: Mapped[date] = mapped_column(Date)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    closed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    periods: Mapped[list["Period"]] = relationship(back_populates="fiscal_year", order_by="Period.number")


class Period(Base):
    __tablename__ = "periods"
    __table_args__ = (UniqueConstraint("fiscal_year_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fiscal_year_id: Mapped[int] = mapped_column(ForeignKey("fiscal_years.id"))
    number: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date] = mapped_column(Date)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)

    fiscal_year: Mapped[FiscalYear] = relationship(back_populates="periods")


class TaxCode(Base):
    """VAT codes. `vat201_field` says where the code lands on the SARS VAT201."""

    __tablename__ = "tax_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    rate: Mapped[Decimal] = mapped_column(ScaledDecimal(4))
    direction: Mapped[str] = mapped_column(String(8))  # OUTPUT (sales) | INPUT (purchases)
    vat201_field: Mapped[str | None] = mapped_column(String(4))
    tax_only: Mapped[bool] = mapped_column(Boolean, default=False)
    claimable: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Account(Base, Timestamps):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    account_type: Mapped[str] = mapped_column(String(12))
    sub_type: Mapped[str] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    system_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    default_tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id", ondelete="SET NULL"))
    tax_non_deductible: Mapped[bool] = mapped_column(Boolean, default=False)

    @property
    def is_control(self) -> bool:
        return self.system_key in {"AR_CONTROL", "AP_CONTROL"}


class CostCentre(Base):
    __tablename__ = "cost_centres"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Currency(Base):
    __tablename__ = "currencies"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    symbol: Mapped[str] = mapped_column(String(6))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ExchangeRate(Base):
    """Rand per one unit of foreign currency (e.g. USD 18.250000)."""

    __tablename__ = "exchange_rates"
    __table_args__ = (UniqueConstraint("currency_code", "rate_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"))
    rate_date: Mapped[date] = mapped_column(Date)
    rate: Mapped[Decimal] = mapped_column(Rate())
    source: Mapped[str | None] = mapped_column(String(60))


class GLTransaction(Base):
    """A posted, balanced journal. Append-only: never updated or deleted."""

    __tablename__ = "gl_transactions"
    __table_args__ = (Index("ix_gl_transactions_source", "source_type", "source_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    txn_date: Mapped[date] = mapped_column(Date, index=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"))
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int | None] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300))
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"), unique=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    lines: Mapped[list["GLLine"]] = relationship(back_populates="transaction", order_by="GLLine.line_no")


class GLLine(Base):
    __tablename__ = "gl_lines"
    __table_args__ = (Index("ix_gl_lines_account_txn", "account_id", "transaction_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("gl_transactions.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    debit: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    description: Mapped[str | None] = mapped_column(String(300))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), index=True)
    tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    foreign_amount: Mapped[Decimal | None] = mapped_column(Money())

    transaction: Mapped[GLTransaction] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship()


class VatEntry(Base):
    """VAT detail for the VAT201. `kind` says what kind of transaction it came from."""

    __tablename__ = "vat_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("gl_transactions.id"), index=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    tax_code_id: Mapped[int] = mapped_column(ForeignKey("tax_codes.id"))
    kind: Mapped[str] = mapped_column(String(20))
    base_amount: Mapped[Decimal] = mapped_column(Money())
    tax_amount: Mapped[Decimal] = mapped_column(Money())
    vat_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    reference: Mapped[str | None] = mapped_column(String(60))


class JournalEntry(Base, Timestamps):
    """A general journal as captured by a user; posting creates a GLTransaction."""

    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str | None] = mapped_column(String(20), unique=True)
    journal_date: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")
    is_opening_balance: Mapped[bool] = mapped_column(Boolean, default=False)
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    reversal_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="journal", order_by="JournalLine.line_no", cascade="all, delete-orphan"
    )


class JournalLine(Base):
    __tablename__ = "journal_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    journal_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    description: Mapped[str | None] = mapped_column(String(300))
    debit: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))

    journal: Mapped[JournalEntry] = relationship(back_populates="lines")


class Budget(Base, Timestamps):
    __tablename__ = "budgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    fiscal_year_id: Mapped[int] = mapped_column(ForeignKey("fiscal_years.id"))
    notes: Mapped[str | None] = mapped_column(Text)

    lines: Mapped[list["BudgetLine"]] = relationship(cascade="all, delete-orphan")


class BudgetLine(Base):
    __tablename__ = "budget_lines"
    __table_args__ = (UniqueConstraint("budget_id", "account_id", "period_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE"))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    period_number: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Money())


class VatReturn(Base, Timestamps):
    __tablename__ = "vat_returns"
    __table_args__ = (UniqueConstraint("period_start", "period_end"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")
    fields: Mapped[dict | None] = mapped_column(JSON)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    sars_reference: Mapped[str | None] = mapped_column(String(60))
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    notes: Mapped[str | None] = mapped_column(Text)


class TaxAdjustment(Base, Timestamps):
    """Income-tax computation adjustments for a year (add-backs and deductions)."""

    __tablename__ = "tax_adjustments"

    id: Mapped[int] = mapped_column(primary_key=True)
    fiscal_year_id: Mapped[int] = mapped_column(ForeignKey("fiscal_years.id"))
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Money())  # positive = add back, negative = deduct
    reference: Mapped[str | None] = mapped_column(String(100))
