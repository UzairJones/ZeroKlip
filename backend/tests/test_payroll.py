"""PAYE, UIF, SDL, ETI, payroll journal, EMP201 and IRP5 summaries."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from tests.conftest import ids
from zeroklip.api.routes.payroll import EmployeeIn
from zeroklip.errors import Invalid
from zeroklip.models import Employee, GLTransaction, PayItem
from zeroklip.services import payroll
from zeroklip.services.company import get_company


def employee(db, actor, number, salary, dob_id="9001015009086", **kw):
    return payroll.save_employee(db, actor, EmployeeIn(
        employee_number=number, first_name=kw.pop("first", "Test"), last_name=kw.pop("last", number), id_number=dob_id,
        start_date=kw.pop("start", date(2025, 1, 1)), basic_salary=D(salary), **kw))


def item(db, code):
    return db.execute(select(PayItem).where(PayItem.code == code)).scalar_one()


def test_paye_uif_sdl_medical_credit(db, actor):
    get_company(db).sdl_liable = True
    emp = employee(db, actor, "E1", "62000", medical_aid_members=2,
                   pay_items=[{"pay_item_id": item(db, "PENSION").id, "amount": D("4650")},
                              {"pay_item_id": item(db, "MEDICAL").id, "amount": D("5700")}])
    run = payroll.create_run(db, actor, 2026, 11, date(2026, 11, 25))
    slip = run.payslips[0]
    # (62 000 - 4 650) x 12 = 688 200 -> 182 479 - 17 820 = 164 659 / 12 = 13 721.58, less 752 credit
    assert slip.paye == D("12969.58")
    assert slip.uif_employee == slip.uif_employer == D("177.12")  # capped at R17 712
    assert slip.sdl == D("620.00")
    assert slip.medical_credit == D("752.00")
    assert slip.net_pay == D("62000") - D("4650") - D("5700") - D("12969.58") - D("177.12")
    assert emp.date_of_birth == date(1990, 1, 1)


def test_bonus_is_taxed_with_the_annual_payment_method(db, actor):
    emp = employee(db, actor, "E2", "30000")
    run = payroll.create_run(db, actor, 2026, 12, date(2026, 12, 20))
    slip = run.payslips[0]
    base_paye = slip.paye
    payroll.update_payslip(db, actor, slip.id, [NS(pay_item_id=item(db, "BASIC").id, amount=D("30000"), note=None),
                                                NS(pay_item_id=item(db, "BONUS").id, amount=D("30000"), note=None)], None)
    from zeroklip.sa import tax_tables as tt

    table = tt.get_tax_year(2027)
    extra = tt.annual_income_tax(D("390000"), table, 36) - tt.annual_income_tax(D("360000"), table, 36)
    assert slip.paye == (base_paye + extra).quantize(D("0.01"))
    assert emp.employee_number == "E2"


def test_retirement_deduction_is_capped(db, actor):
    employee(db, actor, "E3", "40000", pay_items=[{"pay_item_id": item(db, "RA").id, "amount": D("20000")}])
    run = payroll.create_run(db, actor, 2026, 10, date(2026, 10, 25))
    assert run.payslips[0].retirement_deduction == D("11000.00")  # 27.5% of 40 000


def test_eti_bands_from_april_2025():
    emp = Employee(eti_eligible=True, date_of_birth=date(2003, 5, 1), start_date=date(2026, 6, 1))
    period = date(2026, 9, 30)
    # R30.23 an hour (the minimum wage from 2 March 2026) for 160 hours is R4 836.80: the flat R1 500 band
    assert payroll.eti_amount(emp, period, D("4836.80"), D("160")) == D("1500.00")
    assert payroll.eti_amount(emp, period, D("6500"), D("160")) == D("750.00")  # 1500 - 0.75 x 1000
    assert payroll.eti_amount(emp, period, D("7500"), D("160")) == 0
    # 80 hours at the minimum wage grosses up to R4 836.80 (R1 500 band), then x 80/160
    assert payroll.eti_amount(emp, period, D("2418.40"), D("80")) == D("750.00")
    assert payroll.eti_amount(emp, period, D("4000"), D("80")) == 0  # grosses up to R8 000: above the cap
    assert payroll.eti_amount(emp, date(2027, 9, 30), D("5000"), D("160")) == D("750.00")  # second year
    # ETI Act s4: nothing for a month paid below the minimum wage (R4 000 / 173.33 h = R23.08 an hour)
    assert payroll.eti_amount(emp, period, D("4000"), D("173.33")) == 0
    assert payroll.eti_amount(emp, period, D("2000"), D("160")) == 0
    old = Employee(eti_eligible=True, date_of_birth=date(1990, 1, 1), start_date=date(2026, 6, 1))
    assert payroll.eti_amount(old, period, D("4000"), D("160")) == 0  # over 29


def test_finalise_posts_balanced_journal_and_emp201(db, actor):
    _, _, bank = ids(db)
    get_company(db).sdl_liable = True
    employee(db, actor, "E4", "25000", pay_items=[{"pay_item_id": item(db, "MED_ER").id, "amount": D("2000")}],
             medical_aid_members=1)
    run = payroll.create_run(db, actor, 2026, 9, date(2026, 9, 25))
    payroll.finalise(db, actor, run.id)
    txn = db.get(GLTransaction, run.gl_transaction_id)
    assert sum(l.debit for l in txn.lines) == sum(l.credit for l in txn.lines)
    summary = payroll.emp201(db, run)
    slip = run.payslips[0]
    assert summary["paye"] == slip.paye and summary["uif"] == slip.uif_employee * 2
    assert summary["sdl"] == D("270.00")  # 1% of 25 000 + 2 000 fringe benefit
    payroll.pay_emp201(db, actor, run.id, bank.id, date(2026, 10, 7), "EMP201-0926")
    payroll.pay_net_salaries(db, actor, run.id, bank.id, date(2026, 9, 25))
    from zeroklip.errors import Conflict

    with pytest.raises(Conflict, match="already been paid"):
        payroll.pay_net_salaries(db, actor, run.id, bank.id, date(2026, 9, 26))
    with pytest.raises(Conflict, match="already been recorded"):
        payroll.pay_emp201(db, actor, run.id, bank.id, date(2026, 10, 7), "again")
    from zeroklip.services import balances
    from zeroklip.services.company import system_account

    for key in ("PAYE_PAYABLE", "UIF_PAYABLE", "SDL_PAYABLE", "SALARIES_PAYABLE"):
        assert balances.balance(db, system_account(db, key).id) == 0, key
    rows = payroll.irp5_summary(db, 2027)
    codes = rows[0]["codes"]
    assert codes["3601"] == D("25000.00") and codes["3810"] == D("2000.00")
    assert codes["4102"] == slip.paye and codes["4005"] == D("2000.00")


def test_payroll_refuses_unknown_tax_year(db, actor):
    with pytest.raises(Invalid, match="No SARS tax tables"):
        payroll.create_run(db, actor, 2030, 6, date(2030, 6, 25))


def test_partial_month_is_pro_rated(db, actor):
    employee(db, actor, "E5", "30000", start=date(2026, 9, 16))
    run = payroll.create_run(db, actor, 2026, 9, date(2026, 9, 30))
    assert run.payslips[0].gross_earnings == D("15000.00")  # 15 of 30 days
