"""Shared request/response building blocks."""
from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Annotated, Any, Generic, TypeVar

from fastapi import Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

T = TypeVar("T")

MoneyIn = Annotated[Decimal, Field(max_digits=15, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]
QuantityIn = Annotated[Decimal, Field(max_digits=15, decimal_places=4)]
PriceIn = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=4)]
PercentIn = Annotated[Decimal, Field(ge=0, le=100, max_digits=7, decimal_places=4)]
RateIn = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=6)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20,
                                        pattern=r"^[A-Za-z0-9][A-Za-z0-9/._-]*$")]
LongText = Annotated[str, StringConstraints(max_length=5000)]


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int


class Message(BaseModel):
    detail: str


def csv_response(filename: str, header: list[str], rows: list[list[Any]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_csv_safe(value) for value in row])
    data = "﻿" + buffer.getvalue()  # BOM so Excel opens it as UTF-8
    return Response(
        content=data.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formula injection (=, +, -, @ at the start of text)."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            Decimal(value.replace(" ", ""))
            return value  # a negative number is fine
        except Exception:
            return "'" + value
    return value


def pdf_response(filename: str, data: bytes, inline: bool = True) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})
