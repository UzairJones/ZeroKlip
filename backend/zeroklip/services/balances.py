"""Ledger queries: movements and balances per account."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.models import GLLine, GLTransaction
from zeroklip.money import ZERO


def movements(
    db: Session,
    *,
    start: date | None = None,
    end: date | None = None,
    account_ids: list[int] | None = None,
    cost_centre_id: int | None = None,
    customer_id: int | None = None,
    supplier_id: int | None = None,
) -> dict[int, tuple[Decimal, Decimal]]:
    """{account_id: (total debits, total credits)} for transactions dated in [start, end]."""
    query = (
        select(GLLine.account_id, func.sum(GLLine.debit), func.sum(GLLine.credit))
        .join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
        .group_by(GLLine.account_id)
    )
    if start is not None:
        query = query.where(GLTransaction.txn_date >= start)
    if end is not None:
        query = query.where(GLTransaction.txn_date <= end)
    if account_ids is not None:
        query = query.where(GLLine.account_id.in_(account_ids))
    if cost_centre_id is not None:
        query = query.where(GLLine.cost_centre_id == cost_centre_id)
    if customer_id is not None:
        query = query.where(GLLine.customer_id == customer_id)
    if supplier_id is not None:
        query = query.where(GLLine.supplier_id == supplier_id)
    return {row[0]: (row[1] or ZERO, row[2] or ZERO) for row in db.execute(query)}


def balance(db: Session, account_id: int, *, as_at: date | None = None, start: date | None = None) -> Decimal:
    """Debit-positive balance of one account."""
    result = movements(db, start=start, end=as_at, account_ids=[account_id]).get(account_id, (ZERO, ZERO))
    return result[0] - result[1]


def net(debit_credit: tuple[Decimal, Decimal] | None) -> Decimal:
    if not debit_credit:
        return ZERO
    return debit_credit[0] - debit_credit[1]
