"""Column types.

Amounts are stored as scaled integers (cents for money). SQLite has no decimal
type: a NUMERIC column there is a binary float, and summing floats drifts.
Integers behave the same on SQLite and PostgreSQL, so ledger totals are exact
everywhere. Python always sees Decimal.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Text
from sqlalchemy.types import TypeDecorator

from zeroklip.security import crypto


class ScaledDecimal(TypeDecorator):
    """Scaled-integer decimal.

    Careful: SQL arithmetic between two of these columns (e.g. SUM(debit) - SUM(credit))
    loses the type and returns raw scaled integers. Sum each column separately, or wrap
    the expression in type_coerce(expr, Money()).
    """

    impl = BigInteger
    cache_ok = True

    def __init__(self, scale: int = 2):
        super().__init__()
        self.scale = scale

    @property
    def python_type(self):
        return Decimal

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, float):
            raise TypeError("floats are not accepted for amounts; use Decimal")
        number = Decimal(value) if not isinstance(value, Decimal) else value
        scaled = number.scaleb(self.scale)
        if scaled != scaled.to_integral_value():
            raise ValueError(f"{number} has more than {self.scale} decimal places")
        return int(scaled)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Decimal(int(value)).scaleb(-self.scale).quantize(Decimal(1).scaleb(-self.scale))


def Money() -> ScaledDecimal:  # noqa: N802 - reads like a type
    return ScaledDecimal(2)


def Quantity() -> ScaledDecimal:  # noqa: N802
    return ScaledDecimal(4)


def Rate() -> ScaledDecimal:  # noqa: N802
    return ScaledDecimal(6)


class UTCDateTime(TypeDecorator):
    """Stores naive UTC, returns aware UTC (SQLite keeps no offsets)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):  # pragma: no cover - defensive for raw SQLite rows
            value = datetime.fromisoformat(value)
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class EncryptedText(TypeDecorator):
    """AES-GCM encrypted text (see security/crypto.py)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return None
        return crypto.get_cipher().encrypt(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return crypto.get_cipher().decrypt(value)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
