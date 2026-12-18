"""VAT201 field definitions, VAT categories (tax periods) and due dates.

Field meanings follow SARS's "Guide to completing the Value-Added Tax (VAT201)
return" (GEN-ELEC-04-G01): fields 1, 1A and 10 hold VAT-inclusive consideration
and fields 4, 4A and 11 hold the VAT in them (x 15/115); fields 12 and 14-18
hold tax amounts only; credit notes issued are claimed in field 18 and credit
notes received are declared in field 12; bad debts (invoice basis) in field 17.
"""
from __future__ import annotations

from datetime import date, timedelta

from zeroklip.sa.holidays import last_business_day_of_month, previous_business_day

VAT201_FIELDS: list[tuple[str, str, str]] = [
    # (field, label, section)
    ("1", "Standard rate (excluding capital goods and/or services and accommodation)", "output"),
    ("1A", "Standard rate (only capital goods and/or services)", "output"),
    ("2", "Zero rate (excluding goods exported)", "output"),
    ("2A", "Zero rate (only exported goods)", "output"),
    ("3", "Exempt and non-supplies", "output"),
    ("4", "Output tax on field 1", "output"),
    ("4A", "Output tax on field 1A", "output"),
    ("5", "Supply of accommodation exceeding 28 days", "output"),
    ("6", "60% of field 5", "output"),
    ("7", "Supply of accommodation not exceeding 28 days", "output"),
    ("8", "Total of fields 6 and 7", "output"),
    ("9", "Output tax on field 8", "output"),
    ("10", "Change in use and export of second-hand goods", "output"),
    ("11", "Output tax on field 10", "output"),
    ("12", "Other and imported services", "output"),
    ("13", "Total output tax (4 + 4A + 9 + 11 + 12)", "output"),
    ("14", "Capital goods and/or services supplied to you", "input"),
    ("14A", "Capital goods imported by you", "input"),
    ("15", "Other goods and/or services supplied to you (not capital goods)", "input"),
    ("15A", "Other goods imported by you (not capital goods)", "input"),
    ("16", "Change in use", "input"),
    ("17", "Bad debts", "input"),
    ("18", "Other", "input"),
    ("19", "Total input tax (14 + 14A + 15 + 15A + 16 + 17 + 18)", "input"),
    ("20", "VAT payable / (refundable) (13 - 19)", "total"),
]
FIELD_LABELS = {f: label for f, label, _ in VAT201_FIELDS}

# Category -> (months per period, a month in which a period ends)
VAT_CATEGORIES = {
    "A": (2, 1, "Two-monthly, periods ending January, March, May, July, September, November"),
    "B": (2, 2, "Two-monthly, periods ending February, April, June, August, October, December"),
    "C": (1, 1, "Monthly"),
    "D": (6, 2, "Six-monthly, periods ending February and August"),
    "E": (12, None, "Annually, ending at the company's year-end"),
    "F": (4, 2, "Four-monthly, periods ending February, June and October"),
}


def _month_end(year: int, month: int) -> date:
    return date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)


def period_containing(day: date, category: str, year_end_month: int = 2) -> tuple[date, date]:
    """(start, end) of the VAT tax period that contains `day`."""
    length, anchor, _ = VAT_CATEGORIES[category]
    if anchor is None:
        anchor = year_end_month
    # Period-ending months are anchor, anchor+length, ... (mod 12).
    month_index = day.year * 12 + (day.month - 1)
    end_index = month_index
    while (end_index % 12) + 1 not in {((anchor - 1 + k * length) % 12) + 1 for k in range(12 // length)}:
        end_index += 1
    start_index = end_index - length + 1
    start = date(start_index // 12, start_index % 12 + 1, 1)
    end = _month_end(end_index // 12, end_index % 12 + 1)
    return start, end


def periods_between(first: date, last: date, category: str, year_end_month: int = 2) -> list[tuple[date, date]]:
    periods = []
    start, end = period_containing(first, category, year_end_month)
    while start <= last:
        periods.append((start, end))
        start, end = period_containing(end + timedelta(days=1), category, year_end_month)
    return periods


def efiling_due_date(period_end: date, extra_holidays: tuple[str, ...] = ()) -> date:
    """eFiling: return and payment by the last business day of the following month."""
    following = period_end + timedelta(days=1)
    return last_business_day_of_month(following.year, following.month, extra_holidays)


def manual_due_date(period_end: date, extra_holidays: tuple[str, ...] = ()) -> date:
    """Manual submissions: the 25th of the following month (earlier if not a business day)."""
    following = period_end + timedelta(days=1)
    return previous_business_day(date(following.year, following.month, 25), extra_holidays)
