"""Gapless, sequential numbers (VAT Act s20(4)(b) requires serial numbers on tax invoices).

The number is taken with one atomic UPDATE ... RETURNING inside the posting
transaction; if posting fails the increment rolls back with it, so no gaps.
"""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from zeroklip.models import NumberSequence

DEFAULT_SEQUENCES: dict[str, tuple[str, int]] = {
    "QUOTE": ("QUO", 5),
    "INVOICE": ("INV", 5),
    "CREDIT_NOTE": ("CRN", 5),
    "WRITE_OFF": ("BDW", 5),
    "PURCHASE_ORDER": ("PO", 5),
    "SUPPLIER_INVOICE": ("SIN", 5),
    "SUPPLIER_CREDIT_NOTE": ("SCN", 5),
    "RECEIPT": ("RCT", 5),
    "CUSTOMER_REFUND": ("CRF", 5),
    "SUPPLIER_PAYMENT": ("PAY", 5),
    "SUPPLIER_REFUND": ("SRF", 5),
    "CB_RECEIPT": ("CBR", 5),
    "CB_PAYMENT": ("CBP", 5),
    "CB_TRANSFER": ("TRF", 5),
    "JOURNAL": ("JNL", 5),
    "ASSET": ("FA", 4),
    "CUSTOMER": ("C", 4),
    "SUPPLIER": ("S", 4),
    "EMPLOYEE": ("EMP", 3),
}


def ensure_sequences(db: Session) -> None:
    existing = set(db.execute(select(NumberSequence.key)).scalars())
    for key, (prefix, padding) in DEFAULT_SEQUENCES.items():
        if key not in existing:
            db.add(NumberSequence(key=key, prefix=prefix, next_value=1, padding=padding))
    db.flush()


def next_number(db: Session, key: str) -> str:
    row = db.execute(
        update(NumberSequence)
        .where(NumberSequence.key == key)
        .values(next_value=NumberSequence.next_value + 1)
        .returning(NumberSequence.prefix, NumberSequence.next_value, NumberSequence.padding)
    ).one_or_none()
    if row is None:
        raise LookupError(f"no number sequence '{key}'")
    prefix, next_value, padding = row
    return f"{prefix}{next_value - 1:0{padding}d}"


def peek(db: Session, key: str) -> str | None:
    seq = db.get(NumberSequence, key)
    if seq is None:
        return None
    return f"{seq.prefix}{seq.next_value:0{seq.padding}d}"
