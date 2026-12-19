"""SARS tax tables.

A "tax year" is named by the calendar year it ends in: tax year 2027 runs from
1 March 2026 to 28 February 2027. Sources (checked 18 December 2026):
  - Individuals, rebates, thresholds: sars.gov.za/tax-rates/income-tax/rates-of-tax-for-individuals/
  - Companies and SBCs: sars.gov.za/tax-rates/income-tax/companies-trusts-and-small-business-corporations-sbc/
  - Medical tax credits: sars.gov.za/tax-rates/medical-tax-credit-rates/
  - UIF: sars.gov.za/types-of-tax/unemployment-insurance-fund/ (ceiling R17 712/month since 1 June 2021)
  - SDL: sars.gov.za/types-of-tax/skills-development-levy/ (1%, exempt if payroll <= R500 000/yr)
  - ETI: sars.gov.za/types-of-tax/pay-as-you-earn/employment-tax-incentive-eti/ (bands from 1 April 2025)

EVERY FEBRUARY: add the new year's tables after the Budget speech. See
docs/admin/updating-tax-tables.md. Payroll refuses to run for a tax year that
is not in TAX_YEARS rather than silently using old figures.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

D = Decimal


@dataclass(frozen=True)
class Bracket:
    lower: Decimal  # taxable income above this amount...
    base_tax: Decimal  # ...pays this much...
    rate: Decimal  # ...plus this rate on the excess


@dataclass(frozen=True)
class TaxYear:
    year: int
    brackets: tuple[Bracket, ...]
    primary_rebate: Decimal
    secondary_rebate: Decimal  # 65 and older
    tertiary_rebate: Decimal  # 75 and older
    thresholds: tuple[Decimal, Decimal, Decimal]  # under 65, 65-74, 75+
    medical_credit_main: Decimal  # per month, the taxpayer (and also the first dependant)
    medical_credit_additional: Decimal  # per month, each further dependant
    sbc_brackets: tuple[Bracket, ...]
    company_rate: Decimal = D("27")
    retirement_cap_annual: Decimal = D("350000")
    retirement_cap_percent: Decimal = D("27.5")

    @property
    def start(self) -> date:
        return date(self.year - 1, 3, 1)

    @property
    def end(self) -> date:
        return date(self.year, 3, 1) - timedelta(days=1)  # last day of February


TAX_YEARS: dict[int, TaxYear] = {
    2026: TaxYear(
        year=2026,  # 1 March 2025 - 28 February 2026 (unchanged from 2025)
        brackets=(
            Bracket(D("0"), D("0"), D("18")),
            Bracket(D("237100"), D("42678"), D("26")),
            Bracket(D("370500"), D("77362"), D("31")),
            Bracket(D("512800"), D("121475"), D("36")),
            Bracket(D("673000"), D("179147"), D("39")),
            Bracket(D("857900"), D("251258"), D("41")),
            Bracket(D("1817000"), D("644489"), D("45")),
        ),
        primary_rebate=D("17235"),
        secondary_rebate=D("9444"),
        tertiary_rebate=D("3145"),
        thresholds=(D("95750"), D("148217"), D("165689")),
        medical_credit_main=D("364"),
        medical_credit_additional=D("246"),
        sbc_brackets=(
            Bracket(D("0"), D("0"), D("0")),
            Bracket(D("95750"), D("0"), D("7")),
            Bracket(D("365000"), D("18848"), D("21")),
            Bracket(D("550000"), D("57698"), D("27")),
        ),
    ),
    2027: TaxYear(
        year=2027,  # 1 March 2026 - 28 February 2027 (Budget 25 February 2026)
        brackets=(
            Bracket(D("0"), D("0"), D("18")),
            Bracket(D("245100"), D("44118"), D("26")),
            Bracket(D("383100"), D("79998"), D("31")),
            Bracket(D("530200"), D("125599"), D("36")),
            Bracket(D("695800"), D("185215"), D("39")),
            Bracket(D("887000"), D("259783"), D("41")),
            Bracket(D("1878600"), D("666339"), D("45")),
        ),
        primary_rebate=D("17820"),
        secondary_rebate=D("9765"),
        tertiary_rebate=D("3249"),
        thresholds=(D("99000"), D("153250"), D("171300")),
        medical_credit_main=D("376"),
        medical_credit_additional=D("254"),
        sbc_brackets=(
            Bracket(D("0"), D("0"), D("0")),
            Bracket(D("99000"), D("0"), D("7")),
            Bracket(D("365000"), D("18620"), D("21")),
            Bracket(D("550000"), D("57470"), D("27")),
        ),
    ),
}

# Payroll statutory amounts that SARS publishes separately from the Budget tables.
UIF_RATE = D("1")  # % employee, and the same % employer
UIF_MONTHLY_CEILING = D("17712")  # since 1 June 2021
SDL_RATE = D("1")  # % of leviable remuneration
SDL_EXEMPTION_THRESHOLD = D("500000")  # annual payroll at or below this is exempt
SMALL_ITEM_WRITE_OFF = D("7000")  # SARS IN47: items under R7 000 may be written off in full
VAT_STANDARD_RATE = D("15")
VAT_COMPULSORY_THRESHOLD = D("2300000")  # from 1 April 2026 (was R1 million)
VAT_VOLUNTARY_THRESHOLD = D("120000")  # from 1 April 2026 (was R50 000)
FULL_TAX_INVOICE_THRESHOLD = D("5000")  # VAT Act s20: above this a full tax invoice is needed
NO_TAX_INVOICE_THRESHOLD = D("50")  # at or below this no tax invoice is needed


@dataclass(frozen=True)
class EtiBand:
    upper: Decimal  # monthly remuneration below this amount
    first_year: str
    second_year: str


# ETI from 1 April 2025 (age 18-29, monthly remuneration under R7 500). Formulas
# evaluated in services/payroll.py; amounts for an employee working 160 hours.
ETI_MAX_REMUNERATION = D("7500")
ETI_BANDS_FROM_2025_04 = (
    EtiBand(D("2500"), "0.60*R", "0.30*R"),
    EtiBand(D("5500"), "1500", "750"),
    EtiBand(D("7500"), "1500-0.75*(R-5500)", "750-0.375*(R-5500)"),
)
ETI_END_DATE = date(2029, 2, 28)
NATIONAL_MINIMUM_WAGE_HOURLY = D("30.23")  # from 2 March 2026
# National minimum wage per hour, by the date it took effect (National Minimum Wage Act). The ETI Act
# (s4) gives no incentive for a month in which the employee earned less than this.
NATIONAL_MINIMUM_WAGE = (
    (date(2024, 3, 1), D("27.58")),
    (date(2025, 3, 1), D("28.79")),
    (date(2026, 3, 2), NATIONAL_MINIMUM_WAGE_HOURLY),
)


def minimum_wage_on(day: date) -> Decimal:
    """The national minimum hourly wage in force on `day` (the earliest known rate before 2024)."""
    rate = NATIONAL_MINIMUM_WAGE[0][1]
    for start, amount in NATIONAL_MINIMUM_WAGE:
        if day >= start:
            rate = amount
    return rate


def tax_year_for(d: date) -> int:
    """SARS tax year (named by its end year) that contains date d."""
    return d.year + 1 if d.month >= 3 else d.year


def get_tax_year(year: int) -> TaxYear:
    try:
        return TAX_YEARS[year]
    except KeyError:
        known = ", ".join(str(y) for y in sorted(TAX_YEARS))
        raise LookupError(
            f"No SARS tax tables for the {year} tax year (have: {known}). "
            "Add them in zeroklip/sa/tax_tables.py - see docs/admin/updating-tax-tables.md."
        ) from None


def tax_on_brackets(income: Decimal, brackets: tuple[Bracket, ...]) -> Decimal:
    if income <= 0:
        return D("0")
    applicable = brackets[0]
    for bracket in brackets:
        if income > bracket.lower:
            applicable = bracket
    return applicable.base_tax + (income - applicable.lower) * applicable.rate / D("100")


def age_at(dob: date, on: date) -> int:
    years = on.year - dob.year
    if (on.month, on.day) < (dob.month, dob.day):
        years -= 1
    return years


def rebates_for(table: TaxYear, age_at_year_end: int | None) -> Decimal:
    total = table.primary_rebate
    if age_at_year_end is not None and age_at_year_end >= 65:
        total += table.secondary_rebate
    if age_at_year_end is not None and age_at_year_end >= 75:
        total += table.tertiary_rebate
    return total


def annual_income_tax(taxable_income: Decimal, table: TaxYear, age_at_year_end: int | None) -> Decimal:
    """Individual normal tax for a year, after rebates (never negative)."""
    gross = tax_on_brackets(taxable_income, table.brackets)
    return max(D("0"), gross - rebates_for(table, age_at_year_end))


def medical_credit_monthly(table: TaxYear, members: int) -> Decimal:
    """s6A credit: main member amount for each of the first two members, then the additional rate."""
    if members <= 0:
        return D("0")
    if members == 1:
        return table.medical_credit_main
    return table.medical_credit_main * 2 + table.medical_credit_additional * (members - 2)


def company_tax(taxable_income: Decimal, year: int, sbc: bool) -> Decimal:
    table = get_tax_year(year)
    if taxable_income <= 0:
        return D("0")
    if sbc:
        return tax_on_brackets(taxable_income, table.sbc_brackets)
    return taxable_income * table.company_rate / D("100")
