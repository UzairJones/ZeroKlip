"""Unrealised foreign-exchange revaluation (IAS 21 / IFRS for SMEs s30).

Open foreign-currency invoices, credit notes and payments are restated at the
closing rate on the report date. The adjustment is posted on that date and
reversed the next day, so documents keep their historical rates and the
realised difference is still recognised when they are settled.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.errors import Invalid
from zeroklip.models import Customer, Supplier
from zeroklip.money import ZERO, money
from zeroklip.services import allocations, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import system_account


def preview(db: Session, as_at: date, rates: dict[str, Decimal]) -> list[dict]:
    rows = []
    for kind, model in (("customer", Customer), ("supplier", Supplier)):
        for party in db.execute(select(model).where(model.currency_code != "ZAR")).scalars():
            rate = rates.get(party.currency_code)
            if rate is None:
                continue
            for item in allocations.open_items(db, kind, party.id):
                if item["date"] > as_at:
                    continue
                revalued = money(item["outstanding"] * rate)
                delta = item["sign"] * (revalued - item["base_outstanding"])
                if delta:
                    rows.append({"kind": kind, "party_id": party.id, "party": party.name, "number": item["number"],
                                 "currency": party.currency_code, "outstanding": item["outstanding"],
                                 "carrying": item["base_outstanding"], "revalued": revalued, "difference": delta})
    return rows


def revalue(db: Session, actor: Actor, as_at: date, rates: dict[str, Decimal]) -> dict:
    if not rates:
        raise Invalid("Enter closing rates for the currencies to revalue")
    rows = preview(db, as_at, rates)
    if not rows:
        return {"posted": False, "rows": [], "total": ZERO}
    by_party: dict[tuple[str, int, str], Decimal] = defaultdict(lambda: ZERO)
    for r in rows:
        by_party[(r["kind"], r["party_id"], r["currency"])] += r["difference"]
    unrealised = system_account(db, "FX_UNREALISED").id
    ar = system_account(db, "AR_CONTROL").id
    ap = system_account(db, "AP_CONTROL").id
    draft = posting.Draft()
    for (kind, party_id, currency), delta in by_party.items():
        if kind == "customer":  # more rand owed to us = gain
            draft.debit(ar, delta, customer_id=party_id, currency_code=currency, foreign_amount=ZERO,
                        description=f"Revaluation at {as_at.isoformat()}")
            draft.credit(unrealised, delta, description="Unrealised exchange difference")
        else:  # more rand owed by us = loss
            draft.credit(ap, delta, supplier_id=party_id, currency_code=currency, foreign_amount=ZERO,
                         description=f"Revaluation at {as_at.isoformat()}")
            draft.debit(unrealised, delta, description="Unrealised exchange difference")
    txn = posting.post(db, actor, txn_date=as_at, source_type="fx_revaluation", source_id=None,
                       description=f"Foreign currency revaluation at {as_at.isoformat()}", lines=draft.lines,
                       reference="FX-REVAL")
    reversal = posting.reverse(db, actor, txn.id, reversal_date=as_at + timedelta(days=1),
                               description=f"Reversal of revaluation at {as_at.isoformat()}",
                               source_type="fx_revaluation_reversal")
    total = sum((r["difference"] if r["kind"] == "customer" else -r["difference"] for r in rows), ZERO)
    record(db, actor, "revalue", "fx", txn.id, f"Revalued foreign balances at {as_at.isoformat()}: net {total}",
           {"rates": {k: str(v) for k, v in rates.items()}})
    return {"posted": True, "transaction_id": txn.id, "reversal_id": reversal.id, "rows": rows, "total": total}
