"""Employees, pay items, payroll runs, payslips, EMP201 and IRP5 data."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import LongText, Model, MoneyIn, Name, csv_response, pdf_response
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import NotFound
from zeroklip.models import Employee, PayItem, PayrollRun, Payslip
from zeroklip.sa.holidays import previous_business_day
from zeroklip.sa.tax_tables import TAX_YEARS
from zeroklip.security.crypto import mask
from zeroklip.services import payroll, pdf
from zeroklip.services.audit import record
from zeroklip.services.company import extra_holidays, get_company

router = APIRouter(prefix="/payroll", tags=["payroll"])
SENSITIVE = ("id_number", "passport_number", "tax_number", "bank_account_number")


class EmployeePayItemIn(BaseModel):
    pay_item_id: int
    amount: MoneyIn = Field(ge=0)


class EmployeeIn(BaseModel):
    employee_number: str | None = Field(default=None, max_length=20)
    first_name: Name
    last_name: Name
    id_number: str | None = Field(default=None, max_length=20)
    passport_number: str | None = Field(default=None, max_length=30)
    date_of_birth: date | None = None
    tax_number: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    address: LongText | None = None
    job_title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    start_date: date
    termination_date: date | None = None
    termination_reason: str | None = Field(default=None, max_length=200)
    basic_salary: MoneyIn = Field(ge=0)
    hours_per_month: Decimal = Field(default=Decimal("173.33"), gt=0, le=744, decimal_places=2)
    uif_exempt: bool = False
    eti_eligible: bool = False
    medical_aid_members: int = Field(default=0, ge=0, le=20)
    bank_name: str | None = Field(default=None, max_length=60)
    branch_code: str | None = Field(default=None, max_length=10)
    bank_account_number: str | None = Field(default=None, max_length=40)
    bank_account_type: str | None = Field(default=None, max_length=20)
    is_active: bool = True
    pay_items: list[EmployeePayItemIn] | None = None


class EmployeeOut(Model):
    id: int
    employee_number: str
    first_name: str
    last_name: str
    id_number: str | None
    passport_number: str | None
    date_of_birth: date | None
    tax_number: str | None
    email: str | None
    phone: str | None
    address: str | None
    job_title: str | None
    department: str | None
    start_date: date
    termination_date: date | None
    termination_reason: str | None
    basic_salary: Decimal
    hours_per_month: Decimal
    uif_exempt: bool
    eti_eligible: bool
    medical_aid_members: int
    bank_name: str | None
    branch_code: str | None
    bank_account_number: str | None
    bank_account_type: str | None
    is_active: bool
    anonymized_at: datetime | None
    pay_items: list[dict] = []


class PayItemOut(Model):
    id: int
    code: str
    name: str
    kind: str
    sars_code: str | None
    taxable_percent: Decimal
    uif: bool
    sdl: bool
    retirement_fund: bool
    medical_aid: bool
    annual_payment: bool
    account_id: int | None
    liability_account_id: int | None
    is_system: bool
    is_active: bool


class PayItemIn(BaseModel):
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9_]+$")
    name: Name
    kind: str = Field(pattern="^(EARNING|FRINGE_BENEFIT|DEDUCTION|EMPLOYER_CONTRIBUTION)$")
    sars_code: str | None = Field(default=None, pattern=r"^\d{4}$")
    taxable_percent: Decimal = Field(default=Decimal(100), ge=0, le=100, decimal_places=2)
    uif: bool = True
    sdl: bool = True
    retirement_fund: bool = False
    medical_aid: bool = False
    annual_payment: bool = False
    account_id: int | None = None
    liability_account_id: int | None = None
    is_active: bool = True


class RunIn(BaseModel):
    period_year: int = Field(ge=2020, le=2100)
    period_month: int = Field(ge=1, le=12)
    pay_date: date


class PayslipLineIn(BaseModel):
    pay_item_id: int
    amount: MoneyIn = Field(ge=0)
    note: str | None = Field(default=None, max_length=200)


class PayslipIn(BaseModel):
    lines: list[PayslipLineIn] = Field(max_length=100)
    hours_worked: Decimal | None = Field(default=None, gt=0, le=744, decimal_places=2)


class PayIn(BaseModel):
    bank_account_id: int
    payment_date: date
    reference: str | None = Field(default=None, max_length=60)


def employee_out(db, employee: Employee, reveal: bool = False) -> EmployeeOut:
    out = EmployeeOut.model_validate({k: getattr(employee, k) for k in EmployeeOut.model_fields if k != "pay_items"})
    if not reveal:
        for field in SENSITIVE:
            setattr(out, field, mask(getattr(employee, field)))
    out.pay_items = [{"pay_item_id": p.pay_item_id, "amount": p.amount} for p in employee.pay_items]
    return out


@router.get("/employees", response_model=list[EmployeeOut])
def list_employees(ctx: Ctx = Depends(require("payroll:read")), include_inactive: bool = False):
    query = select(Employee).order_by(Employee.employee_number)
    if not include_inactive:
        query = query.where(Employee.is_active.is_(True))
    return [employee_out(ctx.db, e) for e in ctx.db.execute(query).scalars()]


@router.get("/employees/{employee_id}", response_model=EmployeeOut)
def get_employee(employee_id: int, ctx: Ctx = Depends(require("payroll:read")), reveal: bool = False):
    employee = ctx.db.get(Employee, employee_id)
    if employee is None:
        raise NotFound("Employee not found")
    if reveal:
        if not ctx.can("payroll:sensitive"):
            reveal = False
        else:
            record(ctx.db, ctx.actor, "reveal", "employee", employee.id, "Viewed employee ID, tax and bank numbers")
            ctx.db.commit()
    return employee_out(ctx.db, employee, reveal)


@router.post("/employees", response_model=EmployeeOut, status_code=201)
def create_employee(body: EmployeeIn, ctx: Ctx = Depends(require("payroll:write"))):
    employee = payroll.save_employee(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return employee_out(ctx.db, employee)


@router.put("/employees/{employee_id}", response_model=EmployeeOut)
def update_employee(employee_id: int, body: EmployeeIn, ctx: Ctx = Depends(require("payroll:write"))):
    employee = payroll.save_employee(ctx.db, ctx.actor, body, employee_id)
    ctx.db.commit()
    return employee_out(ctx.db, employee)


@router.get("/pay-items", response_model=list[PayItemOut])
def list_pay_items(ctx: Ctx = Depends(require("payroll:read"))):
    return ctx.db.execute(select(PayItem).order_by(PayItem.kind, PayItem.code)).scalars().all()


@router.post("/pay-items", response_model=PayItemOut, status_code=201)
def create_pay_item(body: PayItemIn, ctx: Ctx = Depends(require("payroll:write"))):
    item = PayItem(**body.model_dump(), is_system=False)
    ctx.db.add(item)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "pay_item", item.id, f"Created pay item {item.code}")
    ctx.db.commit()
    return item


@router.put("/pay-items/{item_id}", response_model=PayItemOut)
def update_pay_item(item_id: int, body: PayItemIn, ctx: Ctx = Depends(require("payroll:write"))):
    item = ctx.db.get(PayItem, item_id)
    if item is None:
        raise NotFound("Pay item not found")
    values = body.model_dump()
    if item.is_system:
        values.pop("code")
        values.pop("kind")
    for key, value in values.items():
        setattr(item, key, value)
    record(ctx.db, ctx.actor, "update", "pay_item", item.id, f"Updated pay item {item.code}")
    ctx.db.commit()
    return item


@router.get("/tax-years")
def tax_years(ctx: Ctx = Depends(require("payroll:read"))):
    return [{"year": y, "start": t.start, "end": t.end, "brackets": [{"above": b.lower, "base_tax": b.base_tax,
                                                                        "rate": b.rate} for b in t.brackets],
             "rebates": {"primary": t.primary_rebate, "secondary": t.secondary_rebate, "tertiary": t.tertiary_rebate},
             "thresholds": t.thresholds, "medical_credits": {"main": t.medical_credit_main,
                                                             "additional": t.medical_credit_additional}}
            for y, t in sorted(TAX_YEARS.items(), reverse=True)]


def run_out(db, run: PayrollRun) -> dict:
    company = get_company(db)
    summary = payroll.emp201(db, run)
    following = date(run.period_year + (run.period_month == 12), run.period_month % 12 + 1, 7)
    summary["due_date"] = previous_business_day(following, extra_holidays(company))
    payslips = []
    for payslip in run.payslips:
        employee = db.get(Employee, payslip.employee_id)
        payslips.append({
            "id": payslip.id, "employee_id": employee.id, "employee_number": employee.employee_number,
            "name": employee.full_name, "gross_earnings": payslip.gross_earnings, "taxable_income": payslip.taxable_income,
            "paye": payslip.paye, "uif_employee": payslip.uif_employee, "uif_employer": payslip.uif_employer,
            "sdl": payslip.sdl, "eti": payslip.eti, "medical_credit": payslip.medical_credit,
            "total_deductions": payslip.total_deductions, "employer_contributions": payslip.employer_contributions,
            "net_pay": payslip.net_pay, "hours_worked": payslip.hours_worked, "details": payslip.details,
            "lines": [{"pay_item_id": l.pay_item_id, "amount": l.amount, "note": l.note} for l in payslip.lines],
        })
    return {"id": run.id, "period_year": run.period_year, "period_month": run.period_month, "pay_date": run.pay_date,
            "tax_year": run.tax_year, "status": run.status, "gl_transaction_id": run.gl_transaction_id,
            "emp201_paid": run.emp201_gl_transaction_id is not None, "salaries_paid": run.salaries_entry_id is not None,
            "posted_at": run.posted_at,
            "emp201": summary, "payslips": payslips,
            "totals": {k: sum((p[k] for p in payslips), Decimal(0)) for k in
                       ("gross_earnings", "paye", "uif_employee", "uif_employer", "sdl", "net_pay", "eti")}}


@router.get("/runs")
def list_runs(ctx: Ctx = Depends(require("payroll:read"))):
    runs = ctx.db.execute(select(PayrollRun).order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())).scalars()
    result = []
    for run in runs:
        summary = payroll.emp201(ctx.db, run)
        result.append({"id": run.id, "period_year": run.period_year, "period_month": run.period_month,
                       "pay_date": run.pay_date, "status": run.status, "employees": summary["employees"],
                       "paye": summary["paye"], "total_payable": summary["total_payable"],
                       "net_pay": sum((p.net_pay for p in run.payslips), Decimal(0)),
                       "emp201_paid": run.emp201_gl_transaction_id is not None})
    return result


@router.post("/runs", status_code=201)
def create_run(body: RunIn, ctx: Ctx = Depends(require("payroll:write"))):
    run = payroll.create_run(ctx.db, ctx.actor, body.period_year, body.period_month, body.pay_date)
    ctx.db.commit()
    return run_out(ctx.db, run)


@router.get("/runs/{run_id}")
def get_run(run_id: int, ctx: Ctx = Depends(require("payroll:read"))):
    run = ctx.db.get(PayrollRun, run_id)
    if run is None:
        raise NotFound("Payroll run not found")
    return run_out(ctx.db, run)


@router.post("/runs/{run_id}/regenerate")
def regenerate(run_id: int, ctx: Ctx = Depends(require("payroll:write"))):
    run = payroll.generate(ctx.db, ctx.actor, run_id)
    ctx.db.commit()
    return run_out(ctx.db, run)


@router.put("/payslips/{payslip_id}")
def update_payslip(payslip_id: int, body: PayslipIn, ctx: Ctx = Depends(require("payroll:write"))):
    payslip = payroll.update_payslip(ctx.db, ctx.actor, payslip_id, body.lines, body.hours_worked)
    ctx.db.commit()
    return run_out(ctx.db, ctx.db.get(PayrollRun, payslip.run_id))


@router.post("/runs/{run_id}/finalise")
def finalise(run_id: int, ctx: Ctx = Depends(require("payroll:post"))):
    run = payroll.finalise(ctx.db, ctx.actor, run_id)
    ctx.db.commit()
    return run_out(ctx.db, run)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int, ctx: Ctx = Depends(require("payroll:write"))):
    payroll.delete_run(ctx.db, ctx.actor, run_id)
    ctx.db.commit()


@router.post("/runs/{run_id}/pay-emp201")
def pay_emp201(run_id: int, body: PayIn, ctx: Ctx = Depends(require("payroll:post"))):
    run = payroll.pay_emp201(ctx.db, ctx.actor, run_id, body.bank_account_id, body.payment_date, body.reference)
    ctx.db.commit()
    return run_out(ctx.db, run)


@router.post("/runs/{run_id}/pay-salaries")
def pay_salaries(run_id: int, body: PayIn, ctx: Ctx = Depends(require("payroll:post"))):
    entry = payroll.pay_net_salaries(ctx.db, ctx.actor, run_id, body.bank_account_id, body.payment_date)
    ctx.db.commit()
    return {"cashbook_entry_id": entry.id, "number": entry.number, "total": entry.total}


@router.get("/payslips/{payslip_id}/pdf")
def payslip_pdf(payslip_id: int, ctx: Ctx = Depends(require("payroll:read"))):
    payslip = ctx.db.get(Payslip, payslip_id)
    if payslip is None:
        raise NotFound("Payslip not found")
    run = ctx.db.get(PayrollRun, payslip.run_id)
    ytd = payroll.ytd(ctx.db, payslip.employee_id, run.tax_year, run)
    employee = ctx.db.get(Employee, payslip.employee_id)
    record(ctx.db, ctx.actor, "view", "payslip", payslip.id, "Opened a payslip PDF")
    ctx.db.commit()
    return pdf_response(f"payslip-{employee.employee_number}-{run.period_year}{run.period_month:02d}.pdf",
                        pdf.payslip_pdf(ctx.db, payslip, ytd))


@router.get("/irp5")
def irp5(tax_year: int, ctx: Ctx = Depends(require("payroll:read")),
         format: str | None = Query(default=None, pattern="^(csv)$")):
    rows = payroll.irp5_summary(ctx.db, tax_year)
    if format == "csv":
        codes = sorted({c for r in rows for c in r["codes"]})
        return csv_response(f"irp5-data-{tax_year}.csv", ["employee_number", "name", "periods"] + codes,
                            [[r["employee_number"], r["name"], r["periods"]] + [r["codes"].get(c, "") for c in codes]
                             for r in rows])
    return rows
