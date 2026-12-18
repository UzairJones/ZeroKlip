from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import Money, ScaledDecimal, UTCDateTime, utcnow

DEPRECIATION_METHODS = ("STRAIGHT_LINE", "REDUCING_BALANCE", "NONE")


class AssetCategory(Base, Timestamps):
    __tablename__ = "asset_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    asset_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    accumulated_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    expense_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    method: Mapped[str] = mapped_column(String(20), default="STRAIGHT_LINE")
    useful_life_months: Mapped[int] = mapped_column(Integer, default=36)
    reducing_rate: Mapped[Decimal | None] = mapped_column(ScaledDecimal(4))  # % per year
    tax_write_off_years: Mapped[int | None] = mapped_column(Integer)  # SARS IN47 period
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class FixedAsset(Base, Timestamps):
    __tablename__ = "fixed_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_number: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int] = mapped_column(ForeignKey("asset_categories.id"))
    serial_number: Mapped[str | None] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(120))
    acquisition_date: Mapped[date] = mapped_column(Date)
    cost: Mapped[Decimal] = mapped_column(Money())
    residual_value: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    method: Mapped[str] = mapped_column(String(20), default="STRAIGHT_LINE")
    useful_life_months: Mapped[int] = mapped_column(Integer)
    reducing_rate: Mapped[Decimal | None] = mapped_column(ScaledDecimal(4))
    depreciation_start_date: Mapped[date] = mapped_column(Date)
    opening_accumulated: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    tax_write_off_years: Mapped[int | None] = mapped_column(Integer)
    tax_opening_allowances: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    supplier_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")  # ACTIVE | DISPOSED
    disposal_date: Mapped[date | None] = mapped_column(Date)
    disposal_proceeds: Mapped[Decimal | None] = mapped_column(Money())
    disposal_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    notes: Mapped[str | None] = mapped_column(Text)


class DepreciationRun(Base):
    __tablename__ = "depreciation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_end: Mapped[date] = mapped_column(Date)
    total: Mapped[Decimal] = mapped_column(Money())
    is_disposal: Mapped[bool] = mapped_column(Boolean, default=False)
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DepreciationEntry(Base):
    __tablename__ = "depreciation_entries"
    __table_args__ = (UniqueConstraint("asset_id", "period_end"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("depreciation_runs.id"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("fixed_assets.id"), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money())


__all__ = ["AssetCategory", "FixedAsset", "DepreciationRun", "DepreciationEntry", "DEPRECIATION_METHODS"]
