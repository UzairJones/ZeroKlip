from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import Money, Quantity, Rate, ScaledDecimal, UTCDateTime, utcnow

SALES_TYPES = ("QUOTE", "INVOICE", "CREDIT_NOTE", "WRITE_OFF")
PURCHASE_TYPES = ("PURCHASE_ORDER", "SUPPLIER_INVOICE", "SUPPLIER_CREDIT_NOTE")
DOC_TYPES = SALES_TYPES + PURCHASE_TYPES
POSTABLE_TYPES = ("INVOICE", "CREDIT_NOTE", "WRITE_OFF", "SUPPLIER_INVOICE", "SUPPLIER_CREDIT_NOTE")


class Document(Base, Timestamps):
    """Quotes, tax invoices, credit notes, purchase orders and supplier documents.

    Party name/address/VAT number are copied onto the document when it is saved,
    so a reprinted tax invoice shows the recipient exactly as it was issued.
    """

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("doc_type", "number"),
        CheckConstraint("(customer_id IS NULL) <> (supplier_id IS NULL)", name="one_party"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(24), index=True)
    number: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), index=True)
    doc_date: Mapped[date] = mapped_column(Date, index=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(60))
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"), default="ZAR")
    exchange_rate: Mapped[Decimal] = mapped_column(Rate(), default=Decimal("1"))
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, default=False)
    party_name: Mapped[str | None] = mapped_column(String(200))
    party_address: Mapped[str | None] = mapped_column(Text)
    party_vat_number: Mapped[str | None] = mapped_column(String(20))
    subtotal: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    tax_total: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    base_subtotal: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    base_tax: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    base_total: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(String(300))
    related_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    valid_tax_invoice: Mapped[bool] = mapped_column(Boolean, default=True)
    is_opening_balance: Mapped[bool] = mapped_column(Boolean, default=False)
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    emailed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    lines: Mapped[list["DocumentLine"]] = relationship(
        back_populates="document", order_by="DocumentLine.line_no", cascade="all, delete-orphan"
    )

    @property
    def is_sales(self) -> bool:
        return self.doc_type in SALES_TYPES


class DocumentLine(Base):
    __tablename__ = "document_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"))
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Quantity(), default=Decimal("1"))
    unit_price: Mapped[Decimal] = mapped_column(ScaledDecimal(4), default=Decimal("0"))
    discount_percent: Mapped[Decimal] = mapped_column(ScaledDecimal(4), default=Decimal("0"))
    tax_code_id: Mapped[int | None] = mapped_column(ForeignKey("tax_codes.id"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))
    subtotal: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    tax_amount: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    base_subtotal: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    base_tax: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    cost_value: Mapped[Decimal | None] = mapped_column(Money())

    document: Mapped[Document] = relationship(back_populates="lines")


class RecurringInvoice(Base, Timestamps):
    __tablename__ = "recurring_invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    template_document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    frequency: Mapped[str] = mapped_column(String(10), default="MONTHLY")
    next_run_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    auto_post: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


PAYMENT_KINDS = ("RECEIPT", "CUSTOMER_REFUND", "SUPPLIER_PAYMENT", "SUPPLIER_REFUND")


class Payment(Base, Timestamps):
    """Customer receipts and refunds, supplier payments and refunds.

    `amount` is in the party's currency; `bank_amount` is the rand amount that
    went through the (rand) bank account.
    """

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("kind", "number"),
        CheckConstraint("(customer_id IS NULL) <> (supplier_id IS NULL)", name="one_party"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    number: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), index=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    pay_date: Mapped[date] = mapped_column(Date, index=True)
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"), default="ZAR")
    amount: Mapped[Decimal] = mapped_column(Money())
    bank_amount: Mapped[Decimal] = mapped_column(Money())
    reference: Mapped[str | None] = mapped_column(String(60))
    method: Mapped[str] = mapped_column(String(20), default="EFT")
    notes: Mapped[str | None] = mapped_column(Text)
    allocation_plan: Mapped[list | None] = mapped_column(JSON)
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    reversal_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def exchange_rate(self) -> Decimal:
        if not self.amount:
            return Decimal("1")
        return (self.bank_amount / self.amount).quantize(Decimal("0.000001"))


class Allocation(Base):
    """Settles a source (receipt, credit note, supplier payment...) against a target.

    Customer side: source = RECEIPT payment / CREDIT_NOTE / WRITE_OFF document;
    target = INVOICE document / CUSTOMER_REFUND payment. Supplier side mirrors it.
    Foreign-currency allocations carry the realised exchange difference.
    """

    __tablename__ = "allocations"
    __table_args__ = (
        CheckConstraint("(source_payment_id IS NULL) <> (source_document_id IS NULL)", name="one_source"),
        CheckConstraint("(target_payment_id IS NULL) <> (target_document_id IS NULL)", name="one_target"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    allocation_date: Mapped[date] = mapped_column(Date)
    source_payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"), index=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), index=True)
    target_payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"), index=True)
    target_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money())
    source_base: Mapped[Decimal] = mapped_column(Money())
    target_base: Mapped[Decimal] = mapped_column(Money())
    fx_difference: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    fx_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


__all__ = [
    "Allocation", "Document", "DocumentLine", "Payment", "RecurringInvoice",
    "DOC_TYPES", "SALES_TYPES", "PURCHASE_TYPES", "POSTABLE_TYPES", "PAYMENT_KINDS",
]
