"""Decimal helpers. Money is never a float anywhere in the application."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def D(value) -> Decimal:
    """Convert to Decimal without binary-float surprises."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    try:
        return Decimal(str(value).strip().replace(" ", "")) if isinstance(value, str) else Decimal(value)
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise ValueError(f"not a number: {value!r}") from exc


def money(value) -> Decimal:
    """Round half-up to cents (the SARS and banking convention)."""
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def quantize(value, places: int) -> Decimal:
    return D(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def tax_from_inclusive(amount: Decimal, rate_percent: Decimal) -> Decimal:
    """VAT contained in a VAT-inclusive amount: amount x r / (100 + r)."""
    if not rate_percent:
        return ZERO
    return money(D(amount) * D(rate_percent) / (Decimal(100) + D(rate_percent)))


def tax_from_exclusive(amount: Decimal, rate_percent: Decimal) -> Decimal:
    if not rate_percent:
        return ZERO
    return money(D(amount) * D(rate_percent) / Decimal(100))


def fmt_rand(value) -> str:
    """R 1 234 567.89 - space thousands separator, as used on SA statements."""
    amount = money(value)
    sign = "-" if amount < 0 else ""
    whole, _, cents = f"{abs(amount):.2f}".partition(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return f"{sign}R {' '.join(groups) or '0'}.{cents}"


def fmt_amount(value, currency: str = "ZAR") -> str:
    if currency == "ZAR":
        return fmt_rand(value)
    amount = money(value)
    sign = "-" if amount < 0 else ""
    whole, _, cents = f"{abs(amount):.2f}".partition(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return f"{sign}{currency} {' '.join(groups) or '0'}.{cents}"
