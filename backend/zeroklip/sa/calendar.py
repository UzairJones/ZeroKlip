"""Compliance calendar: SARS, CIPC and Compensation Fund deadlines.

Rules used (business-day adjustments use SA public holidays):
  - VAT201: eFiling return + payment by the last business day of the month after
    the tax period; manual returns by the 25th.
  - EMP201 (PAYE, UIF, SDL): within 7 days after month end; if the 7th is not a
    business day, the last business day before it.
  - EMP501: interim reconciliation (March-August) by 31 October; annual
    reconciliation (March-February) by 31 May.
  - IRP6 provisional tax (companies): 1st at the end of month 6 of the year of
    assessment, 2nd at year-end, optional 3rd top-up 6 months after year-end
    (7 months for a February year-end).
  - ITR14 company return: within 12 months after the financial year-end.
  - CIPC annual return: within 30 business days after the incorporation anniversary.
  - COIDA Return of Earnings: by 31 May.
Confirm dates on SARS eFiling: SARS can extend or change filing seasons.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta

from zeroklip.sa.holidays import add_business_days, previous_business_day
from zeroklip.sa.vat import efiling_due_date, manual_due_date, periods_between

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")


@dataclass
class Deadline:
    due: date
    category: str
    title: str
    description: str
    period_start: date | None = None
    period_end: date | None = None
    done: bool = False

    def as_dict(self) -> dict:
        data = asdict(self)
        for key in ("due", "period_start", "period_end"):
            if data[key] is not None:
                data[key] = data[key].isoformat()
        return data


def month_end(year: int, month: int) -> date:
    return date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def build_calendar(
    *,
    start: date,
    end: date,
    vat_registered: bool,
    vat_category: str,
    year_end_month: int,
    has_employees: bool,
    incorporation_date: date | None,
    extra_holidays: tuple[str, ...] = (),
) -> list[Deadline]:
    items: list[Deadline] = []

    if vat_registered:
        for p_start, p_end in periods_between(start - timedelta(days=400), end, vat_category, year_end_month):
            due = efiling_due_date(p_end, extra_holidays)
            if start <= due <= end:
                label = f"{MONTHS[p_start.month - 1][:3]} {p_start.year} - {MONTHS[p_end.month - 1][:3]} {p_end.year}"
                items.append(Deadline(
                    due, "VAT", f"VAT201 return and payment ({label})",
                    "Submit on SARS eFiling and pay by this date. Manual (branch) submissions are due "
                    f"by {manual_due_date(p_end, extra_holidays).isoformat()}.",
                    p_start, p_end,
                ))

    year, month = start.year, start.month
    # Wide range: a year-end 13 months back still has its ITR14 ahead, and one
    # 18 months ahead already has its first provisional payment in the window.
    for offset in range(-14, 20):
        y, m = _shift_month(year, month, offset)
        if has_employees:
            ny, nm = _shift_month(y, m, 1)
            due = previous_business_day(date(ny, nm, 7), extra_holidays)
            if start <= due <= end:
                items.append(Deadline(
                    due, "Payroll", f"EMP201 for {MONTHS[m - 1]} {y}",
                    "Declare and pay PAYE, UIF and SDL for the month on eFiling (less any ETI claimed).",
                    date(y, m, 1), month_end(y, m),
                ))
            if m == 10:
                due = previous_business_day(date(y, 10, 31), extra_holidays)
                if start <= due <= end:
                    items.append(Deadline(
                        due, "Payroll", f"EMP501 interim reconciliation (March - August {y})",
                        "Reconcile the six months' EMP201s with IRP5/IT3(a) data and submit via e@syFile/eFiling.",
                    ))
            if m == 5:
                due = previous_business_day(date(y, 5, 31), extra_holidays)
                if start <= due <= end:
                    items.append(Deadline(
                        due, "Payroll", f"EMP501 annual reconciliation (March {y - 1} - February {y})",
                        "Submit the annual reconciliation and issue IRP5/IT3(a) certificates to employees.",
                    ))
                    items.append(Deadline(
                        due, "Labour", f"COIDA Return of Earnings ({y})",
                        "Submit the Return of Earnings to the Compensation Fund (CF Online).",
                    ))

        if m == year_end_month:
            ye = month_end(y, m)
            fy_label = f"year ending {ye.isoformat()}"
            first_y, first_m = _shift_month(y, m, -6)
            third_y, third_m = _shift_month(y, m, 7 if year_end_month == 2 else 6)
            candidates = [
                (previous_business_day(month_end(first_y, first_m), extra_holidays),
                 f"IRP6 provisional tax - 1st payment ({fy_label})",
                 "Estimate the year's taxable income and pay at least half of the estimated tax."),
                (previous_business_day(ye, extra_holidays),
                 f"IRP6 provisional tax - 2nd payment ({fy_label})",
                 "Pay the balance of the estimated tax for the year (penalties apply to under-estimates)."),
                (previous_business_day(month_end(third_y, third_m), extra_holidays),
                 f"IRP6 provisional tax - 3rd (top-up) payment ({fy_label})",
                 "Optional top-up payment to avoid interest on underpaid tax."),
                (previous_business_day(month_end(y + 1, m), extra_holidays),
                 f"ITR14 company income tax return ({fy_label})",
                 "Submit the ITR14 with the annual financial statements within 12 months of year-end."),
            ]
            for due, title, description in candidates:
                if start <= due <= end:
                    items.append(Deadline(due, "Income tax", title, description))

    if incorporation_date:
        for y in range(start.year - 1, end.year + 1):
            try:
                anniversary = incorporation_date.replace(year=y)
            except ValueError:  # 29 February
                anniversary = date(y, 2, 28)
            due = add_business_days(anniversary, 30, extra_holidays)
            if start <= due <= end:
                items.append(Deadline(
                    due, "CIPC", f"CIPC annual return ({y})",
                    "File the annual return and confirm beneficial ownership on the CIPC portal.",
                ))

    items.sort(key=lambda d: (d.due, d.category, d.title))
    return items
