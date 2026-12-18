from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import EncryptedText, Money, ScaledDecimal, UTCDateTime

PAY_ITEM_KINDS = ("EARNING", "FRINGE_BENEFIT", "DEDUCTION", "EMPLOYER_CONTRIBUTION")


class Employee(Base, Timestamps):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_number: Mapped[str] = mapped_column(String(20), unique=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    id_number: Mapped[str | None] = mapped_column(EncryptedText())
    passport_number: Mapped[str | None] = mapped_column(EncryptedText())
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    tax_number: Mapped[str | None] = mapped_column(EncryptedText())
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(Text)
    job_title: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    termination_date: Mapped[date | None] = mapped_column(Date)
    termination_reason: Mapped[str | None] = mapped_column(String(200))
    basic_salary: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    hours_per_month: Mapped[Decimal] = mapped_column(ScaledDecimal(2), default=Decimal("173.33"))
    uif_exempt: Mapped[bool] = mapped_column(Boolean, default=False)
    eti_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    medical_aid_members: Mapped[int] = mapped_column(Integer, default=0)
    bank_name: Mapped[str | None] = mapped_column(String(60))
    branch_code: Mapped[str | None] = mapped_column(String(10))
    bank_account_number: Mapped[str | None] = mapped_column(EncryptedText())
    bank_account_type: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    anonymized_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    pay_items: Mapped[list["EmployeePayItem"]] = relationship(cascade="all, delete-orphan")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class PayItem(Base, Timestamps):
    """Earnings, fringe benefits, deductions and employer contributions, with their SARS codes."""

    __tablename__ = "pay_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))
    sars_code: Mapped[str | None] = mapped_column(String(6))
    taxable_percent: Mapped[Decimal] = mapped_column(ScaledDecimal(2), default=Decimal("100"))
    uif: Mapped[bool] = mapped_column(Boolean, default=True)
    sdl: Mapped[bool] = mapped_column(Boolean, default=True)
    retirement_fund: Mapped[bool] = mapped_column(Boolean, default=False)
    medical_aid: Mapped[bool] = mapped_column(Boolean, default=False)
    annual_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    liability_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class EmployeePayItem(Base):
    """Recurring monthly amounts per employee (allowances, fund contributions...)."""

    __tablename__ = "employee_pay_items"
    __table_args__ = (UniqueConstraint("employee_id", "pay_item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    pay_item_id: Mapped[int] = mapped_column(ForeignKey("pay_items.id"))
    amount: Mapped[Decimal] = mapped_column(Money())


class PayrollRun(Base, Timestamps):
    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("period_year", "period_month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    period_year: Mapped[int] = mapped_column(Integer)
    period_month: Mapped[int] = mapped_column(Integer)
    pay_date: Mapped[date] = mapped_column(Date)
    tax_year: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")
    gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    emp201_gl_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("gl_transactions.id"))
    salaries_entry_id: Mapped[int | None] = mapped_column(ForeignKey("cashbook_entries.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    payslips: Mapped[list["Payslip"]] = relationship(cascade="all, delete-orphan", order_by="Payslip.id")


class Payslip(Base):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    gross_earnings: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    taxable_income: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    retirement_deduction: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    paye: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    uif_employee: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    uif_employer: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    sdl: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    eti: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    medical_credit: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    total_deductions: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    employer_contributions: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    net_pay: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0"))
    hours_worked: Mapped[Decimal | None] = mapped_column(ScaledDecimal(2))
    details: Mapped[dict | None] = mapped_column(JSON)

    lines: Mapped[list["PayslipLine"]] = relationship(cascade="all, delete-orphan", order_by="PayslipLine.id")


class PayslipLine(Base):
    __tablename__ = "payslip_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    payslip_id: Mapped[int] = mapped_column(ForeignKey("payslips.id", ondelete="CASCADE"), index=True)
    pay_item_id: Mapped[int] = mapped_column(ForeignKey("pay_items.id"))
    amount: Mapped[Decimal] = mapped_column(Money())
    note: Mapped[str | None] = mapped_column(String(200))
