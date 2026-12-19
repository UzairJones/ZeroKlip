"""Monthly payroll: PAYE, UIF, SDL, ETI, payslips, the payroll journal, EMP201 and IRP5 data.

PAYE uses SARS's annualised (averaging) method for monthly employees:
  annual equivalent = (periodic taxable remuneration - allowable retirement contributions) x 12
  monthly PAYE      = (tax on annual equivalent - age rebates) / 12
  annual payments   = tax on (annual equivalent + bonus) - tax on annual equivalent (taxed in full this month)
  minus the s6A medical scheme fees tax credit for the month (never below nil).
Retirement contributions (employee + employer fringe benefit) are deductible up to
27.5% of remuneration, capped at R350 000 a year (R29 166.67 a month).
UIF: 1% employee + 1% employer on remuneration up to R17 712 a month.
SDL: 1% of leviable remuneration when the employer is liable (payroll > R500 000 a year).
ETI: bands from 1 April 2025 for qualifying employees aged 18-29 earning under R7 500.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import Employee, EmployeePayItem, PayItem, PayrollRun, Payslip, PayslipLine
from zeroklip.money import ZERO, money
from zeroklip.sa import tax_tables as tt
from zeroklip.sa.validators import id_number_birth_date, id_number_problem, tax_number_problem
from zeroklip.services import posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company, system_account
from zeroklip.services.periods import month_end

D = Decimal
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")

# ---------------------------------------------------------------- employees


def validate_employee(values: dict) -> None:
    if values.get("id_number") and "•" not in values["id_number"]:
        problem = id_number_problem(values["id_number"])
        if problem:
            raise Invalid(f"ID number: {problem}")
    if values.get("tax_number") and "•" not in values["tax_number"]:
        problem = tax_number_problem(values["tax_number"])
        if problem:
            raise Invalid(f"Tax number: {problem}")


def save_employee(db: Session, actor: Actor, data, employee_id: int | None = None) -> Employee:
    from zeroklip.services import numbering

    values = data.model_dump(exclude_unset=True)
    pay_items = values.pop("pay_items", None)
    validate_employee(values)
    for secret in ("id_number", "passport_number", "tax_number", "bank_account_number"):
        if values.get(secret) and "•" in values[secret]:
            values.pop(secret)  # masked value sent back unchanged
    if values.get("id_number") and not values.get("date_of_birth"):
        values["date_of_birth"] = id_number_birth_date(values["id_number"])
    if employee_id is None:
        if not values.get("employee_number"):
            values["employee_number"] = numbering.next_number(db, "EMPLOYEE")
        employee = Employee(**values)
        db.add(employee)
        db.flush()
        action = "create"
    else:
        employee = db.get(Employee, employee_id)
        if employee is None:
            raise NotFound("Employee not found")
        if employee.anonymized_at:
            raise Conflict("This employee record has been anonymised")
        for key, value in values.items():
            setattr(employee, key, value)
        action = "update"
    if pay_items is not None:
        employee.pay_items.clear()  # through the relationship, so the loaded collection stays current
        db.flush()
        for entry in pay_items:
            item = db.get(PayItem, entry["pay_item_id"])
            if item is None or item.code == "BASIC":
                raise Invalid("Choose valid recurring pay items (basic salary is set on the employee)")
            if entry["amount"] > 0:
                employee.pay_items.append(EmployeePayItem(pay_item_id=item.id, amount=money(entry["amount"])))
    db.flush()
    record(db, actor, action, "employee", employee.id, f"{'Added' if action == 'create' else 'Updated'} employee "
           f"{employee.employee_number}", {"changed": sorted(values)})
    return employee


# ---------------------------------------------------------------- calculations


def tax_year_of(year: int, month: int) -> int:
    return year + 1 if month >= 3 else year


def eti_amount(employee: Employee, period_end: date, remuneration: Decimal, hours: Decimal | None) -> Decimal:
    if not employee.eti_eligible or period_end > tt.ETI_END_DATE or remuneration <= 0:
        return ZERO
    if employee.date_of_birth is None:
        return ZERO
    age = tt.age_at(employee.date_of_birth, period_end)
    if age < 18 or age > 29:
        return ZERO
    months_employed = (period_end.year * 12 + period_end.month) - (employee.start_date.year * 12 + employee.start_date.month) + 1
    if months_employed < 1 or months_employed > 24:
        return ZERO
    first_year = months_employed <= 12
    worked = hours if hours and hours > 0 else D(160)
    if remuneration / worked < tt.minimum_wage_on(period_end):
        return ZERO   # ETI Act s4: no incentive for a month paid below the minimum wage
    grossed = remuneration * D(160) / worked if worked < 160 else remuneration
    new_bands = period_end >= date(2025, 4, 1)
    low, flat_top, cap = (D(2500), D(5500), D(7500)) if new_bands else (D(2000), D(4500), D(6500))
    if grossed >= cap:
        return ZERO
    if grossed < low:
        pct = (D("0.60") if first_year else D("0.30")) if new_bands else (D("0.75") if first_year else D("0.375"))
        amount = grossed * pct
    elif grossed < flat_top:
        amount = D(1500) if first_year else D(750)
    else:
        amount = (D(1500) - D("0.75") * (grossed - flat_top)) if first_year else (D(750) - D("0.375") * (grossed - flat_top))
    if worked < 160:
        amount = amount * worked / D(160)
    return money(max(amount, ZERO))


def calculate(db: Session, run: PayrollRun, payslip: Payslip) -> Payslip:
    employee = db.get(Employee, payslip.employee_id)
    table = tt.get_tax_year(run.tax_year)
    company = get_company(db)
    items = {i.id: i for i in db.execute(select(PayItem)).scalars()}
    periodic = annual = cash = retirement = deductions = employer = uif_base = sdl_base = medical_paid = ZERO
    for line in payslip.lines:
        item = items[line.pay_item_id]
        amount = line.amount
        taxable = amount * item.taxable_percent / D(100)
        if item.kind == "EARNING":
            cash += amount
            if item.annual_payment:
                annual += taxable
            else:
                periodic += taxable
        elif item.kind == "FRINGE_BENEFIT":
            periodic += taxable
            employer += amount
            if item.retirement_fund:
                retirement += amount
        elif item.kind == "DEDUCTION":
            deductions += amount
            if item.retirement_fund:
                retirement += amount
        elif item.kind == "EMPLOYER_CONTRIBUTION":
            employer += amount
        if item.medical_aid:
            medical_paid += amount
        if item.uif and item.kind in ("EARNING", "FRINGE_BENEFIT"):
            uif_base += amount
        if item.sdl and item.kind in ("EARNING", "FRINGE_BENEFIT"):
            sdl_base += amount * item.taxable_percent / D(100) if item.taxable_percent < 100 else amount

    monthly_cap = table.retirement_cap_annual / D(12)
    allowable = min(retirement, periodic * table.retirement_cap_percent / D(100), monthly_cap)
    allowable = money(max(allowable, ZERO))
    taxable_month = max(periodic - allowable, ZERO)
    annual_equivalent = taxable_month * 12
    age = tt.age_at(employee.date_of_birth, table.end) if employee.date_of_birth else None
    tax_periodic_year = tt.annual_income_tax(annual_equivalent, table, age)
    paye_periodic = tax_periodic_year / D(12)
    paye_annual = ZERO
    if annual > 0:
        paye_annual = tt.annual_income_tax(annual_equivalent + annual, table, age) - tax_periodic_year
    credit_available = tt.medical_credit_monthly(table, employee.medical_aid_members) if medical_paid > 0 else ZERO
    gross_tax = paye_periodic + paye_annual
    credit_used = min(credit_available, gross_tax)
    paye = money(max(gross_tax - credit_used, ZERO))

    uif_employee = uif_employer = ZERO
    if not employee.uif_exempt:
        uif_employee = uif_employer = money(min(uif_base, tt.UIF_MONTHLY_CEILING) * tt.UIF_RATE / D(100))
    sdl = money(sdl_base * tt.SDL_RATE / D(100)) if company.sdl_liable else ZERO
    period_end = month_end(run.period_year, run.period_month)
    eti = eti_amount(employee, period_end, cash + ZERO, payslip.hours_worked or employee.hours_per_month)

    payslip.gross_earnings = money(cash)
    payslip.taxable_income = money(periodic + annual - allowable)
    payslip.retirement_deduction = allowable
    payslip.paye = paye
    payslip.uif_employee = uif_employee
    payslip.uif_employer = uif_employer
    payslip.sdl = sdl
    payslip.eti = eti
    payslip.medical_credit = money(credit_used)
    payslip.total_deductions = money(deductions) + paye + uif_employee
    payslip.employer_contributions = money(employer) + uif_employer + sdl
    payslip.net_pay = money(cash) - payslip.total_deductions
    payslip.details = {
        "tax_year": run.tax_year, "age_at_year_end": age, "annual_equivalent": str(money(annual_equivalent)),
        "tax_on_annual_equivalent": str(money(tax_periodic_year)), "annual_payments": str(money(annual)),
        "tax_on_annual_payments": str(money(paye_annual)), "medical_credit_available": str(credit_available),
        "uif_base": str(money(uif_base)), "sdl_base": str(money(sdl_base)),
    }
    hours = payslip.hours_worked or employee.hours_per_month
    if employee.eti_eligible and cash > 0 and hours and cash / hours < tt.minimum_wage_on(period_end):
        payslip.details["eti_note"] = (f"No ETI: R{money(cash / hours)} an hour is below the minimum wage of "
                                       f"R{tt.minimum_wage_on(period_end)} (ETI Act s4)")
    if payslip.net_pay < 0:
        raise Invalid(f"Net pay for {employee.employee_number} would be negative ({payslip.net_pay}); "
                      "reduce the deductions")
    return payslip


# ---------------------------------------------------------------- runs


def create_run(db: Session, actor: Actor, year: int, month: int, pay_date: date) -> PayrollRun:
    if not 1 <= month <= 12:
        raise Invalid("Month must be 1-12")
    tax_year = tax_year_of(year, month)
    try:
        tt.get_tax_year(tax_year)
    except LookupError as exc:
        raise Invalid(str(exc)) from None
    if db.execute(select(PayrollRun.id).where(PayrollRun.period_year == year, PayrollRun.period_month == month)).first():
        raise Conflict(f"A payroll for {MONTHS[month - 1]} {year} already exists")
    run = PayrollRun(period_year=year, period_month=month, pay_date=pay_date, tax_year=tax_year,
                     created_by_id=actor.user_id)
    db.add(run)
    db.flush()
    generate(db, actor, run.id)
    record(db, actor, "create", "payroll_run", run.id, f"Created payroll for {MONTHS[month - 1]} {year}")
    return run


def _employed_days(employee: Employee, start: date, end: date) -> int:
    first = max(employee.start_date, start)
    last = min(employee.termination_date or end, end)
    return max((last - first).days + 1, 0)


def generate(db: Session, actor: Actor, run_id: int) -> PayrollRun:
    """(Re)create payslips for everyone employed in the month, from their recurring pay items."""
    run = _draft_run(db, run_id)
    run.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it
    start = date(run.period_year, run.period_month, 1)
    end = month_end(run.period_year, run.period_month)
    basic = db.execute(select(PayItem).where(PayItem.code == "BASIC")).scalar_one()
    run.payslips.clear()
    db.flush()
    employees = db.execute(select(Employee).where(Employee.is_active.is_(True), Employee.start_date <= end)
                           .order_by(Employee.employee_number)).scalars().all()
    for employee in employees:
        if employee.termination_date and employee.termination_date < start:
            continue
        days = _employed_days(employee, start, end)
        month_days = (end - start).days + 1
        payslip = Payslip(run_id=run.id, employee_id=employee.id, hours_worked=employee.hours_per_month)
        salary = money(employee.basic_salary * D(days) / D(month_days))
        if salary > 0:
            payslip.lines.append(PayslipLine(pay_item_id=basic.id, amount=salary,
                                             note=None if days == month_days else f"{days} of {month_days} days"))
        for recurring in employee.pay_items:
            payslip.lines.append(PayslipLine(pay_item_id=recurring.pay_item_id, amount=recurring.amount))
        run.payslips.append(payslip)
        db.flush()
        calculate(db, run, payslip)
    db.flush()
    return run


def _draft_run(db: Session, run_id: int) -> PayrollRun:
    run = db.get(PayrollRun, run_id)
    if run is None:
        raise NotFound("Payroll run not found")
    if run.status != "DRAFT":
        raise Conflict("This payroll is finalised; it cannot be changed")
    return run


def update_payslip(db: Session, actor: Actor, payslip_id: int, lines, hours_worked: Decimal | None) -> Payslip:
    payslip = db.get(Payslip, payslip_id)
    if payslip is None:
        raise NotFound("Payslip not found")
    run = _draft_run(db, payslip.run_id)
    run.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it
    payslip.lines.clear()
    db.flush()
    for entry in lines:
        item = db.get(PayItem, entry.pay_item_id)
        if item is None or not item.is_active:
            raise Invalid("Choose an active pay item")
        if entry.amount < 0:
            raise Invalid("Pay item amounts cannot be negative")
        if entry.amount > 0:
            payslip.lines.append(PayslipLine(pay_item_id=item.id, amount=money(entry.amount), note=entry.note))
    payslip.hours_worked = hours_worked
    db.flush()
    calculate(db, run, payslip)
    record(db, actor, "update", "payslip", payslip.id, "Changed payslip lines")
    return payslip


def finalise(db: Session, actor: Actor, run_id: int) -> PayrollRun:
    run = _draft_run(db, run_id)
    if not run.payslips:
        raise Invalid("There are no payslips in this payroll")
    company = get_company(db)
    if company.segregation_of_duties and run.created_by_id == actor.user_id:
        raise Forbidden("Segregation of duties is on: another user must finalise this payroll")
    for payslip in run.payslips:
        calculate(db, run, payslip)
    items = {i.id: i for i in db.execute(select(PayItem)).scalars()}
    draft = posting.Draft()
    by_account: dict[tuple[int, str], Decimal] = defaultdict(lambda: ZERO)
    totals = defaultdict(lambda: ZERO)
    for payslip in run.payslips:
        for line in payslip.lines:
            item = items[line.pay_item_id]
            if item.kind == "EARNING":
                account = item.account_id or system_account(db, "SALARIES_EXPENSE").id
                by_account[(account, "debit")] += line.amount
            elif item.kind in ("FRINGE_BENEFIT", "EMPLOYER_CONTRIBUTION"):
                account = item.account_id or system_account(db, "EMPLOYER_CONTRIB_EXPENSE").id
                liability = item.liability_account_id or system_account(db, "DEDUCTIONS_PAYABLE").id
                by_account[(account, "debit")] += line.amount
                by_account[(liability, "credit")] += line.amount
            elif item.kind == "DEDUCTION":
                liability = item.liability_account_id or system_account(db, "DEDUCTIONS_PAYABLE").id
                by_account[(liability, "credit")] += line.amount
        for key in ("paye", "uif_employee", "uif_employer", "sdl", "net_pay", "eti"):
            totals[key] += getattr(payslip, key)
    label = f"Payroll {MONTHS[run.period_month - 1]} {run.period_year}"
    for (account, side), amount in sorted(by_account.items()):
        (draft.debit if side == "debit" else draft.credit)(account, amount, description=label)
    draft.credit(system_account(db, "PAYE_PAYABLE").id, totals["paye"], description=f"{label}: PAYE")
    draft.debit(system_account(db, "UIF_EXPENSE").id, totals["uif_employer"], description=f"{label}: employer UIF")
    draft.credit(system_account(db, "UIF_PAYABLE").id, totals["uif_employee"] + totals["uif_employer"],
                 description=f"{label}: UIF")
    draft.debit(system_account(db, "SDL_EXPENSE").id, totals["sdl"], description=f"{label}: SDL")
    draft.credit(system_account(db, "SDL_PAYABLE").id, totals["sdl"], description=f"{label}: SDL")
    draft.credit(system_account(db, "SALARIES_PAYABLE").id, totals["net_pay"], description=f"{label}: net pay")
    txn = posting.post(db, actor, txn_date=month_end(run.period_year, run.period_month), source_type="payroll",
                       source_id=run.id, description=label, lines=draft.lines,
                       reference=f"PAY-{run.period_year}{run.period_month:02d}")
    run.status = "POSTED"
    run.gl_transaction_id = txn.id
    run.posted_by_id = actor.user_id
    run.posted_at = utcnow()
    record(db, actor, "post", "payroll_run", run.id, f"Finalised {label}", {k: v for k, v in totals.items()})
    return run


def delete_run(db: Session, actor: Actor, run_id: int) -> None:
    run = _draft_run(db, run_id)
    record(db, actor, "delete", "payroll_run", run.id,
           f"Deleted draft payroll {MONTHS[run.period_month - 1]} {run.period_year}")
    db.delete(run)


def emp201(db: Session, run: PayrollRun) -> dict:
    paye = sum((p.paye for p in run.payslips), ZERO)
    uif = sum((p.uif_employee + p.uif_employer for p in run.payslips), ZERO)
    sdl = sum((p.sdl for p in run.payslips), ZERO)
    eti = sum((p.eti for p in run.payslips), ZERO)
    eti_used = min(eti, paye)
    return {
        "period": f"{MONTHS[run.period_month - 1]} {run.period_year}", "tax_year": run.tax_year,
        "paye": paye, "uif": uif, "sdl": sdl, "eti_calculated": eti, "eti_utilised": eti_used,
        "eti_carried_forward": eti - eti_used, "total_payable": paye + uif + sdl - eti_used,
        "employees": len(run.payslips),
        "due_date": None,
    }


def pay_emp201(db: Session, actor: Actor, run_id: int, bank_account_id: int, on: date, reference: str | None) -> PayrollRun:
    from zeroklip.models import BankAccount

    run = db.get(PayrollRun, run_id)
    if run is None or run.status != "POSTED":
        raise Conflict("Finalise the payroll before paying the EMP201")
    if run.emp201_gl_transaction_id:
        raise Conflict("The EMP201 for this payroll has already been recorded as paid")
    bank = db.get(BankAccount, bank_account_id)
    if bank is None:
        raise Invalid("Choose a bank account")
    summary = emp201(db, run)
    draft = posting.Draft()
    label = f"EMP201 {summary['period']}"
    draft.debit(system_account(db, "PAYE_PAYABLE").id, summary["paye"], description=f"{label}: PAYE")
    draft.debit(system_account(db, "UIF_PAYABLE").id, summary["uif"], description=f"{label}: UIF")
    draft.debit(system_account(db, "SDL_PAYABLE").id, summary["sdl"], description=f"{label}: SDL")
    draft.credit(system_account(db, "ETI_INCOME").id, summary["eti_utilised"], description=f"{label}: ETI")
    draft.credit(bank.account_id, summary["total_payable"], description=label)
    txn = posting.post(db, actor, txn_date=on, source_type="emp201", source_id=run.id, description=label,
                       lines=draft.lines, reference=reference or label[:60])
    run.emp201_gl_transaction_id = txn.id
    return run


def pay_net_salaries(db: Session, actor: Actor, run_id: int, bank_account_id: int, on: date):
    from types import SimpleNamespace

    from zeroklip.services import cashbook

    run = db.get(PayrollRun, run_id)
    if run is None or run.status != "POSTED":
        raise Conflict("Finalise the payroll before paying salaries")
    if run.salaries_entry_id:
        raise Conflict("Net salaries for this payroll have already been paid")
    total = sum((p.net_pay for p in run.payslips), ZERO)
    label = f"Net salaries {MONTHS[run.period_month - 1]} {run.period_year}"
    entry = cashbook.save(db, actor, SimpleNamespace(
        kind="PAYMENT", bank_account_id=bank_account_id, entry_date=on, payee="Employees (net pay)",
        reference=f"SAL-{run.period_year}{run.period_month:02d}", description=label,
        lines=[SimpleNamespace(account_id=system_account(db, "SALARIES_PAYABLE").id, description=label,
                               amount=total, tax_code_id=None, cost_centre_id=None)]))
    entry = cashbook.post(db, actor, entry.id)
    run.salaries_entry_id = entry.id
    return entry


def ytd(db: Session, employee_id: int, tax_year: int, up_to_run: PayrollRun | None = None) -> dict:
    query = (select(Payslip).join(PayrollRun).where(Payslip.employee_id == employee_id,
                                                    PayrollRun.tax_year == tax_year,
                                                    PayrollRun.status == "POSTED"))
    totals = defaultdict(lambda: ZERO)
    for payslip in db.execute(query).scalars():
        run = db.get(PayrollRun, payslip.run_id)
        if up_to_run and (run.period_year, run.period_month) > (up_to_run.period_year, up_to_run.period_month):
            continue
        for key in ("gross_earnings", "taxable_income", "paye", "uif_employee", "net_pay"):
            totals[key] += getattr(payslip, key)
    return dict(totals)


def irp5_summary(db: Session, tax_year: int) -> list[dict]:
    """Per employee: totals by SARS source code for the tax year (for EMP501 / IRP5 preparation)."""
    items = {i.id: i for i in db.execute(select(PayItem)).scalars()}
    result = []
    for employee in db.execute(select(Employee).order_by(Employee.employee_number)).scalars():
        codes: dict[str, Decimal] = defaultdict(lambda: ZERO)
        payslips = db.execute(select(Payslip).join(PayrollRun).where(
            Payslip.employee_id == employee.id, PayrollRun.tax_year == tax_year,
            PayrollRun.status == "POSTED")).scalars().all()
        if not payslips:
            continue
        gross = ZERO
        for payslip in payslips:
            for line in payslip.lines:
                item = items[line.pay_item_id]
                if item.sars_code:
                    codes[item.sars_code] += line.amount
                if item.kind in ("EARNING", "FRINGE_BENEFIT"):
                    gross += line.amount
            # Employer + employee medical contributions together make up 4005 for the credit
            codes["4102"] += payslip.paye
            codes["4141"] += payslip.uif_employee + payslip.uif_employer
            codes["4142"] += payslip.sdl
            codes["4116"] += payslip.medical_credit
        medical_er = sum((line.amount for p in payslips for line in p.lines if items[line.pay_item_id].code == "MED_ER"), ZERO)
        codes["4005"] += medical_er
        codes["3699"] = gross
        codes["4149"] = codes["4102"] + codes["4141"] + codes["4142"]
        result.append({"employee_id": employee.id, "employee_number": employee.employee_number,
                       "name": employee.full_name, "periods": len(payslips),
                       "codes": {k: v for k, v in sorted(codes.items()) if v}})
    return result
