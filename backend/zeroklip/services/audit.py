"""Hash-chained audit log.

Each entry stores the hash of the previous entry, so editing or deleting an old
row (outside the application - the table is append-only by trigger) breaks the
chain and `verify_chain` reports where. Details never hold personal
information values, only field names, so anonymising a customer later is
complete (POPIA) without rewriting history.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.models import AuditHead, AuditLog

GENESIS = "0" * 64


@dataclass(frozen=True)
class Actor:
    user_id: int | None
    email: str | None
    role: str | None = None
    ip: str | None = None

    @classmethod
    def system(cls, label: str = "system") -> "Actor":
        return cls(user_id=None, email=label, role="admin", ip=None)


def jsonable(value):
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _canonical(entry_id: int, at: datetime, user_id, user_email, ip, action, entity_type,
               entity_id, summary, details) -> str:
    at_text = at.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="microseconds")
    payload = {
        "id": entry_id, "at": at_text, "user_id": user_id, "user_email": user_email, "ip": ip,
        "action": action, "entity_type": entity_type, "entity_id": entity_id,
        "summary": summary, "details": details,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _digest(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


def record(
    db: Session,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id=None,
    summary: str = "",
    details: dict | None = None,
) -> AuditLog:
    head = db.execute(select(AuditHead).where(AuditHead.id == 1).with_for_update()).scalar_one_or_none()
    if head is None:
        head = AuditHead(id=1, last_hash=GENESIS, entries=0)
        db.add(head)
        db.flush()
    entry_id = head.entries + 1
    at = utcnow()
    clean_details = jsonable(details) if details else None
    entity = None if entity_id is None else str(entity_id)
    summary = summary[:500]
    canonical = _canonical(entry_id, at, actor.user_id, actor.email, actor.ip, action, entity_type,
                           entity, summary, clean_details)
    entry_hash = _digest(head.last_hash, canonical)
    entry = AuditLog(
        id=entry_id, at=at, user_id=actor.user_id, user_email=actor.email, ip=actor.ip, action=action,
        entity_type=entity_type, entity_id=entity, summary=summary, details=clean_details,
        prev_hash=head.last_hash, hash=entry_hash,
    )
    db.add(entry)
    head.entries = entry_id
    head.last_hash = entry_hash
    db.flush()
    return entry


def verify_chain(db: Session) -> dict:
    """Recompute every hash. Returns {"ok": bool, "entries": n, "broken_at": id | None, "reason": ...}."""
    prev = GENESIS
    count = 0
    expected_id = 1
    for entry in db.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        count += 1
        if entry.id != expected_id:
            return {"ok": False, "entries": count, "broken_at": entry.id,
                    "reason": f"entry {expected_id} is missing"}
        if entry.prev_hash != prev:
            return {"ok": False, "entries": count, "broken_at": entry.id,
                    "reason": "previous-hash link does not match"}
        canonical = _canonical(entry.id, entry.at, entry.user_id, entry.user_email, entry.ip, entry.action,
                               entry.entity_type, entry.entity_id, entry.summary, entry.details)
        if _digest(prev, canonical) != entry.hash:
            return {"ok": False, "entries": count, "broken_at": entry.id, "reason": "entry content was altered"}
        prev = entry.hash
        expected_id += 1
    head = db.get(AuditHead, 1)
    if head is not None and (head.entries != count or head.last_hash != prev):
        return {"ok": False, "entries": count, "broken_at": None,
                "reason": "the newest entries were removed (head does not match)"}
    return {"ok": True, "entries": count, "broken_at": None, "reason": None}
