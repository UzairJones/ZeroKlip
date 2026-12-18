from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import EncryptedText, Money, UTCDateTime


class _Party(Timestamps):
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_person: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    vat_number: Mapped[str | None] = mapped_column(String(20))
    registration_number: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(80))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    country: Mapped[str] = mapped_column(String(60), default="South Africa")
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"), default="ZAR")
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    default_tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id", ondelete="SET NULL"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text)
    anonymized_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Customer(Base, _Party):
    __tablename__ = "customers"

    credit_limit: Mapped[Decimal | None] = mapped_column(Money())


class Supplier(Base, _Party):
    __tablename__ = "suppliers"

    default_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    bank_name: Mapped[str | None] = mapped_column(String(60))
    branch_code: Mapped[str | None] = mapped_column(String(10))
    bank_account_number: Mapped[str | None] = mapped_column(EncryptedText())
    bank_account_type: Mapped[str | None] = mapped_column(String(20))
