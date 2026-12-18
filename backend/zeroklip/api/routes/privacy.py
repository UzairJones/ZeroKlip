"""POPIA: data subject requests, security incident register, exports, retention, anonymisation."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from zeroklip.api.common import LongText, Model
from zeroklip.api.deps import Ctx, require
from zeroklip.db.types import utcnow
from zeroklip.errors import NotFound
from zeroklip.models import DataSubjectRequest, SecurityIncident
from zeroklip.services import privacy
from zeroklip.services.audit import record

router = APIRouter(prefix="/privacy", tags=["privacy"])


class RequestIn(BaseModel):
    request_type: str = Field(pattern="^(ACCESS|CORRECTION|DELETION|OBJECTION)$")
    subject_type: str = Field(pattern="^(customer|supplier|employee|user|other)$")
    subject_id: int | None = None
    requester_name: str = Field(min_length=2, max_length=200)
    requester_contact: str | None = Field(default=None, max_length=200)
    received_date: date
    due_date: date | None = None
    status: str = Field(default="OPEN", pattern="^(OPEN|IN_PROGRESS|COMPLETED|REFUSED)$")
    identity_verified: bool = False
    response_notes: LongText | None = None


class RequestOut(Model):
    id: int
    request_type: str
    subject_type: str
    subject_id: int | None
    requester_name: str
    requester_contact: str | None
    received_date: date
    due_date: date
    status: str
    identity_verified: bool
    response_notes: str | None
    completed_at: datetime | None
    created_at: datetime


class IncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    discovered_at: datetime
    description: LongText = Field(min_length=10)
    data_affected: LongText | None = None
    subjects_affected: int | None = Field(default=None, ge=0)
    severity: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    status: str = Field(default="OPEN", pattern="^(OPEN|CONTAINED|CLOSED)$")
    regulator_notified_on: date | None = None
    regulator_reference: str | None = Field(default=None, max_length=100)
    subjects_notified_on: date | None = None
    remediation: LongText | None = None


class IncidentOut(Model):
    id: int
    title: str
    discovered_at: datetime
    description: str
    data_affected: str | None
    subjects_affected: int | None
    severity: str
    status: str
    regulator_notified_on: date | None
    regulator_reference: str | None
    subjects_notified_on: date | None
    remediation: str | None
    created_at: datetime


class AnonymiseIn(BaseModel):
    reason: str = Field(min_length=10, max_length=300)


@router.get("/requests", response_model=list[RequestOut])
def list_requests(ctx: Ctx = Depends(require("privacy:read"))):
    return ctx.db.execute(select(DataSubjectRequest).order_by(DataSubjectRequest.received_date.desc())).scalars().all()


@router.post("/requests", response_model=RequestOut, status_code=201)
def create_request(body: RequestIn, ctx: Ctx = Depends(require("privacy:write"))):
    values = body.model_dump()
    values["due_date"] = values["due_date"] or body.received_date + timedelta(days=30)
    item = DataSubjectRequest(**values, handled_by_id=ctx.user.id)
    ctx.db.add(item)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "privacy_request", item.id, f"Logged a POPIA {body.request_type.lower()} request")
    ctx.db.commit()
    return item


@router.put("/requests/{request_id}", response_model=RequestOut)
def update_request(request_id: int, body: RequestIn, ctx: Ctx = Depends(require("privacy:write"))):
    item = ctx.db.get(DataSubjectRequest, request_id)
    if item is None:
        raise NotFound("Request not found")
    for key, value in body.model_dump().items():
        if key == "due_date" and value is None:
            continue
        setattr(item, key, value)
    if body.status in ("COMPLETED", "REFUSED") and item.completed_at is None:
        item.completed_at = utcnow()
    record(ctx.db, ctx.actor, "update", "privacy_request", item.id, f"Updated POPIA request ({item.status.lower()})")
    ctx.db.commit()
    return item


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(ctx: Ctx = Depends(require("privacy:read"))):
    return ctx.db.execute(select(SecurityIncident).order_by(SecurityIncident.discovered_at.desc())).scalars().all()


@router.post("/incidents", response_model=IncidentOut, status_code=201)
def create_incident(body: IncidentIn, ctx: Ctx = Depends(require("privacy:write"))):
    item = SecurityIncident(**body.model_dump(), reported_by_id=ctx.user.id)
    ctx.db.add(item)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "security_incident", item.id, f"Logged security incident: {body.title}")
    ctx.db.commit()
    return item


@router.put("/incidents/{incident_id}", response_model=IncidentOut)
def update_incident(incident_id: int, body: IncidentIn, ctx: Ctx = Depends(require("privacy:write"))):
    item = ctx.db.get(SecurityIncident, incident_id)
    if item is None:
        raise NotFound("Incident not found")
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    record(ctx.db, ctx.actor, "update", "security_incident", item.id, f"Updated security incident ({item.status.lower()})")
    ctx.db.commit()
    return item


@router.get("/retention")
def retention(ctx: Ctx = Depends(require("privacy:read"))):
    return privacy.retention_report(ctx.db)


@router.get("/subjects/{subject_type}/{subject_id}/export")
def export_subject(subject_type: str, subject_id: int, ctx: Ctx = Depends(require("privacy:write"))):
    data = privacy.export_subject(ctx.db, ctx.actor, subject_type, subject_id)
    ctx.db.commit()
    return JSONResponse(data, headers={
        "Content-Disposition": f'attachment; filename="personal-information-{subject_type}-{subject_id}.json"'})


@router.post("/subjects/{subject_type}/{subject_id}/anonymise")
def anonymise(subject_type: str, subject_id: int, body: AnonymiseIn, ctx: Ctx = Depends(require("privacy:write"))):
    result = privacy.anonymise(ctx.db, ctx.actor, subject_type, subject_id, body.reason)
    ctx.db.commit()
    return result
