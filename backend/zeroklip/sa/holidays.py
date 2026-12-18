"""South African public holidays (Public Holidays Act 36 of 1994).

When a public holiday falls on a Sunday, the following Monday is a public
holiday. Once-off holidays (e.g. election days) are configured per company in
Settings and passed in as `extra`.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

FIXED = (
    (1, 1, "New Year's Day"),
    (3, 21, "Human Rights Day"),
    (4, 27, "Freedom Day"),
    (5, 1, "Workers' Day"),
    (6, 16, "Youth Day"),
    (8, 9, "National Women's Day"),
    (9, 24, "Heritage Day"),
    (12, 16, "Day of Reconciliation"),
    (12, 25, "Christmas Day"),
    (12, 26, "Day of Goodwill"),
)


def easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ll = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ll) // 451
    month, day = divmod(h + ll - 7 * m + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=64)
def _statutory(year: int) -> dict[date, str]:
    holidays: dict[date, str] = {}
    for month, day, name in FIXED:
        holidays[date(year, month, day)] = name
    easter = easter_sunday(year)
    holidays[easter - timedelta(days=2)] = "Good Friday"
    holidays[easter + timedelta(days=1)] = "Family Day"
    for day, name in list(holidays.items()):
        if day.weekday() == 6:  # Sunday -> Monday off
            monday = day + timedelta(days=1)
            while monday in holidays:
                monday += timedelta(days=1)
            holidays[monday] = f"{name} (observed)"
    return holidays


def public_holidays(year: int, extra: list[str] | tuple[str, ...] = ()) -> dict[date, str]:
    result = dict(_statutory(year))
    for text in extra:
        try:
            day = date.fromisoformat(str(text)[:10])
        except ValueError:
            continue
        if day.year == year:
            result.setdefault(day, "Special public holiday")
    return dict(sorted(result.items()))


def is_business_day(day: date, extra: tuple[str, ...] = ()) -> bool:
    return day.weekday() < 5 and day not in public_holidays(day.year, extra)


def previous_business_day(day: date, extra: tuple[str, ...] = ()) -> date:
    """`day` itself if it is a business day, else the last business day before it (SARS rule)."""
    while not is_business_day(day, extra):
        day -= timedelta(days=1)
    return day


def last_business_day_of_month(year: int, month: int, extra: tuple[str, ...] = ()) -> date:
    first_next = date(year + (month == 12), month % 12 + 1, 1)
    return previous_business_day(first_next - timedelta(days=1), extra)


def add_business_days(day: date, count: int, extra: tuple[str, ...] = ()) -> date:
    while count > 0:
        day += timedelta(days=1)
        if is_business_day(day, extra):
            count -= 1
    return day
