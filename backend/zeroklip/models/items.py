from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import Money, Quantity, ScaledDecimal, UTCDateTime, utcnow

ITEM_TYPES = ("SERVICE", "STOCK", "NON_STOCK")


class Item(Base, Timestamps):
    """Products and services. STOCK items keep a quantity and a weighted average cost."""

    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    item_type: Mapped[str] = mapped_column(String(10), default="SERVICE")
    unit: Mapped[str] = mapped_column(String(20), default="each")
    sales_price: Mapped[Decimal] = mapped_column(ScaledDecimal(4), default=Decimal("0"))
    purchase_price: Mapped[Decimal] = mapped_column(ScaledDecimal(4), default=Decimal("0"))
    income_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    expense_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    sales_tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    purchase_tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    quantity_on_hand: Mapped[Decimal] = mapped_column(Quantity(), default=Decimal("0"))
    average_cost: Mapped[Decimal] = mapped_column(ScaledDecimal(4), default=Decimal("0"))
    reorder_level: Mapped[Decimal | None] = mapped_column(Quantity())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    movement_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Quantity())  # + in, - out
    unit_cost: Mapped[Decimal] = mapped_column(ScaledDecimal(4))
    value: Mapped[Decimal] = mapped_column(Money())  # + in, - out
    balance_quantity: Mapped[Decimal] = mapped_column(Quantity())
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int | None] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(60))
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
