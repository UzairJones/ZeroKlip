from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import EncryptedText, Money, UTCDateTime, utcnow

BANK_ACCOUNT_TYPES = ("CHEQUE", "SAVINGS", "CREDIT_CARD", "CASH", "OTHER")


class BankAccount(Base, Timestamps):
    __tablename__ = "bank_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), unique=True)
    bank_name: Mapped[str | None] = mapped_column(String(60))
    branch_code: Mapped[str | None] = mapped_column(String(10))
    account_number: Mapped[str | None] = mapped_column(EncryptedText())
    account_type: Mapped[str] = mapped_column(String(12), default="CHEQUE")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CashbookEntry(Base, Timestamps):
    """Bank receipts/payments that are not customer or supplier settlements, and transfers."""

    __tablename__ = "cashbook_entries"
    __table_args__ = (UniqueConstraint("kind", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # RECEIPT | PAYMENT | TRANSFER
    number: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"), index=True)
    to_bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    payee: Mapped[str | None] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(String(300))
    total: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    reversal_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    lines: Mapped[list["CashbookLine"]] = relationship(
        back_populates="entry", order_by="CashbookLine.line_no", cascade="all, delete-orphan"
    )


class CashbookLine(Base):
    __tablename__ = "cashbook_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("cashbook_entries.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    description: Mapped[str | None] = mapped_column(String(300))
    amount: Mapped[Decimal] = mapped_column(Money())  # VAT inclusive
    tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    tax_amount: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    net_amount: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))

    entry: Mapped[CashbookEntry] = relationship(back_populates="lines")


class StatementImport(Base):
    __tablename__ = "statement_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    filename: Mapped[str] = mapped_column(String(200))
    file_format: Mapped[str] = mapped_column(String(10))
    line_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class StatementLine(Base):
    __tablename__ = "statement_lines"
    __table_args__ = (UniqueConstraint("bank_account_id", "fingerprint"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"), index=True)
    import_id: Mapped[int | None] = mapped_column(ForeignKey("statement_imports.id"))
    line_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(300))
    reference: Mapped[str | None] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Money())  # + money in, - money out
    balance: Mapped[Decimal | None] = mapped_column(Money())
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default="UNMATCHED")
    matched_gl_line_id: Mapped[int | None] = mapped_column(ForeignKey("gl_lines.id"), unique=True)
    matched_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    matched_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class BankRule(Base, Timestamps):
    """'If the statement description contains X, book it to account Y with VAT code Z'."""

    __tablename__ = "bank_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    match_text: Mapped[str] = mapped_column(String(120))
    direction: Mapped[str] = mapped_column(String(4), default="ANY")  # ANY | IN | OUT
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    payee: Mapped[str | None] = mapped_column(String(200))
    priority: Mapped[int] = mapped_column(Integer, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Reconciliation(Base):
    __tablename__ = "reconciliations"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"), index=True)
    statement_date: Mapped[date] = mapped_column(Date)
    statement_balance: Mapped[Decimal] = mapped_column(Money())
    opening_balance: Mapped[Decimal] = mapped_column(Money())
    status: Mapped[str] = mapped_column(String(12), default="IN_PROGRESS")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    completed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    reconciliation_id: Mapped[int] = mapped_column(ForeignKey("reconciliations.id", ondelete="CASCADE"), index=True)
    gl_line_id: Mapped[int] = mapped_column(ForeignKey("gl_lines.id"), unique=True)
