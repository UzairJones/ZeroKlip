"""South African rules: tax tables, payroll statutory amounts, validators, holidays, VAT periods."""
from datetime import date
from decimal import Decimal as D

import pytest

from zeroklip.sa import tax_tables as tt
from zeroklip.sa.calendar import build_calendar
from zeroklip.sa.holidays import easter_sunday, is_business_day, last_business_day_of_month, public_holidays
from zeroklip.sa.validators import (
    company_registration_problem,
    id_number_birth_date,
    id_number_problem,
    vat_number_problem,
)
from zeroklip.sa.vat import efiling_due_date, manual_due_date, period_containing


@pytest.mark.parametrize("year", sorted(tt.TAX_YEARS))
def test_brackets_are_continuous(year):
    """Each bracket's base tax must equal the tax at the top of the previous bracket."""
    table = tt.TAX_YEARS[year]
    for previous, current in zip(table.brackets, table.brackets[1:]):
        expected = previous.base_tax + (current.lower - previous.lower) * previous.rate / 100
        assert current.base_tax == expected, (year, current.lower)


@pytest.mark.parametrize("year", sorted(tt.TAX_YEARS))
def test_thresholds_follow_from_rebates(year):
    table = tt.TAX_YEARS[year]
    under65, over65, over75 = table.thresholds
    rebates = (table.primary_rebate, table.primary_rebate + table.secondary_rebate,
               table.primary_rebate + table.secondary_rebate + table.tertiary_rebate)
    for threshold, rebate in zip((under65, over65, over75), rebates):
        # SARS publishes thresholds rounded to the rand
        assert abs(tt.tax_on_brackets(threshold, table.brackets) - rebate) < 1


def test_2027_published_figures():
    table = tt.get_tax_year(2027)
    assert table.brackets[1].lower == D("245100") and table.brackets[-1].base_tax == D("666339")
    assert (table.primary_rebate, table.secondary_rebate, table.tertiary_rebate) == (D("17820"), D("9765"), D("3249"))
    assert tt.medical_credit_monthly(table, 1) == D("376")
    assert tt.medical_credit_monthly(table, 2) == D("752")
    assert tt.medical_credit_monthly(table, 4) == D("752") + 2 * D("254")


def test_annual_tax_and_age_rebates():
    table = tt.get_tax_year(2027)
    # 688 200 falls in the 36% bracket: 125 599 + 36% x 158 000 = 182 479, less the primary rebate.
    assert tt.annual_income_tax(D("688200"), table, 37) == D("164659")
    assert tt.annual_income_tax(D("688200"), table, 66) == D("164659") - D("9765")
    assert tt.annual_income_tax(D("90000"), table, 30) == 0  # under the threshold


def test_company_and_sbc_tax():
    assert tt.company_tax(D("1000000"), 2027, sbc=False) == D("270000")
    assert tt.company_tax(D("99000"), 2027, sbc=True) == 0
    assert tt.company_tax(D("365000"), 2027, sbc=True) == D("18620")
    assert tt.company_tax(D("600000"), 2027, sbc=True) == D("57470") + D("13500")


def test_unknown_tax_year_is_refused():
    with pytest.raises(LookupError, match="No SARS tax tables"):
        tt.get_tax_year(2031)


def test_tax_year_naming():
    assert tt.tax_year_for(date(2026, 3, 1)) == 2027
    assert tt.tax_year_for(date(2027, 2, 28)) == 2027
    assert tt.get_tax_year(2027).end == date(2027, 2, 28)


def test_id_number_validation():
    assert id_number_problem("9001015009086") is None
    assert "check digit" in id_number_problem("9001015009087")
    assert "13 digits" in id_number_problem("12345")
    assert "date of birth" in id_number_problem("9013015009086")
    assert id_number_birth_date("9001015009086") == date(1990, 1, 1)


def test_vat_and_registration_numbers():
    assert vat_number_problem("4123456789") is None
    assert vat_number_problem("5123456789") is not None
    assert vat_number_problem("412345678") is not None
    assert company_registration_problem("2021/123456/07") is None
    assert company_registration_problem("2021-123456-07") is not None


def test_public_holidays_2026():
    holidays = public_holidays(2026)
    assert easter_sunday(2026) == date(2026, 4, 5)
    assert holidays[date(2026, 4, 3)] == "Good Friday"
    assert holidays[date(2026, 4, 6)] == "Family Day"
    # 9 August 2026 is a Sunday, so Monday 10 August is a public holiday
    assert date(2026, 8, 10) in holidays
    assert not is_business_day(date(2026, 12, 16))
    assert date(2026, 3, 30) not in holidays


def test_extra_holidays_are_respected():
    assert is_business_day(date(2026, 11, 4))
    assert not is_business_day(date(2026, 11, 4), ("2026-11-04",))


def test_vat_categories_and_due_dates():
    assert period_containing(date(2026, 9, 15), "B") == (date(2026, 9, 1), date(2026, 10, 31))
    assert period_containing(date(2026, 9, 15), "A") == (date(2026, 8, 1), date(2026, 9, 30))
    assert period_containing(date(2026, 1, 10), "A") == (date(2025, 12, 1), date(2026, 1, 31))
    assert period_containing(date(2026, 9, 15), "C") == (date(2026, 9, 1), date(2026, 9, 30))
    assert period_containing(date(2026, 9, 15), "D") == (date(2026, 9, 1), date(2027, 2, 28))
    assert period_containing(date(2026, 9, 15), "F") == (date(2026, 7, 1), date(2026, 10, 31))
    assert period_containing(date(2026, 9, 15), "E", year_end_month=2) == (date(2026, 3, 1), date(2027, 2, 28))
    # eFiling: last business day of the next month; manual: the 25th
    assert efiling_due_date(date(2026, 10, 31)) == date(2026, 11, 30)
    assert efiling_due_date(date(2026, 12, 31)) == date(2027, 1, 29)  # 31 Jan 2027 is a Sunday
    assert manual_due_date(date(2026, 6, 30)) == date(2026, 7, 24)  # 25 July 2026 is a Saturday
    assert last_business_day_of_month(2026, 5) == date(2026, 5, 29)


def test_compliance_calendar():
    items = build_calendar(start=date(2026, 12, 1), end=date(2027, 12, 31), vat_registered=True, vat_category="B",
                           year_end_month=2, has_employees=True, incorporation_date=date(2021, 3, 15))
    titles = [i.title for i in items]
    emp201_dec = next(i for i in items if i.title == "EMP201 for December 2026")
    assert emp201_dec.due == date(2027, 1, 7)  # Thursday
    emp201_feb = next(i for i in items if i.title == "EMP201 for February 2027")
    assert emp201_feb.due == date(2027, 3, 5)  # 7 March 2027 is a Sunday -> Friday 5th
    assert any("IRP6" in t and "1st" in t for t in titles)
    assert any("ITR14" in t for t in titles)
    assert any(t.startswith("CIPC annual return") for t in titles)
    assert any(t.startswith("EMP501 annual") for t in titles)
    vat = [i for i in items if i.category == "VAT"]
    assert vat[0].due == date(2027, 1, 29)
    assert all(i.due >= date(2026, 12, 1) for i in items)
