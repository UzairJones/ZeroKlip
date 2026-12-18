"""Users, roles and the audit log."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import Model, Name, csv_response
from zeroklip.api.deps import Ctx, require
from zeroklip.models import AuditLog, User
from zeroklip.security.rbac import ROLES
from zeroklip.services import auth, setup
from zeroklip.services.audit import verify_chain

router = APIRouter(tags=["admin"])


class UserOut(Model):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    must_change_password: bool
    mfa_enabled: bool
    locked_until: datetime | None
    last_login_at: datetime | None
    created_at: datetime


class UserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    full_name: Name
    role: str
    temporary_password: str = Field(max_length=200)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    role: str | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    temporary_password: str = Field(max_length=200)


@router.get("/roles")
def roles(ctx: Ctx = Depends(require("settings:read"))):
    return [{"key": key, "label": value["label"], "description": value["description"],
             "permissions": sorted(value["permissions"])} for key, value in ROLES.items()]


@router.get("/users", response_model=list[UserOut])
def list_users(ctx: Ctx = Depends(require("users:manage"))):
    return ctx.db.execute(select(User).order_by(User.full_name)).scalars().all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, ctx: Ctx = Depends(require("users:manage"))):
    from zeroklip.sa.validators import email_problem
    from zeroklip.errors import Invalid

    problem = email_problem(body.email)
    if problem:
        raise Invalid(problem)
    user = setup.create_user(ctx.db, ctx.actor, email=body.email, full_name=body.full_name, role=body.role,
                             password=body.temporary_password, must_change_password=True)
    ctx.db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, ctx: Ctx = Depends(require("users:manage"))):
    user = auth.update_user(ctx.db, user_id, ctx.actor, full_name=body.full_name, role=body.role,
                            is_active=body.is_active)
    ctx.db.commit()
    return user


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(user_id: int, body: PasswordReset, ctx: Ctx = Depends(require("users:manage"))):
    user = auth.admin_reset_password(ctx.db, user_id, body.temporary_password, ctx.actor)
    ctx.db.commit()
    return user


@router.post("/users/{user_id}/reset-mfa", response_model=UserOut)
def reset_mfa(user_id: int, ctx: Ctx = Depends(require("users:manage"))):
    user = auth.admin_reset_mfa(ctx.db, user_id, ctx.actor)
    ctx.db.commit()
    return user


@router.post("/users/{user_id}/unlock", response_model=UserOut)
def unlock(user_id: int, ctx: Ctx = Depends(require("users:manage"))):
    user = auth.unlock(ctx.db, user_id, ctx.actor)
    ctx.db.commit()
    return user


class AuditOut(Model):
    id: int
    at: datetime
    user_email: str | None
    ip: str | None
    action: str
    entity_type: str
    entity_id: str | None
    summary: str
    details: dict | None


@router.get("/audit")
def audit_log(
    ctx: Ctx = Depends(require("audit:read")),
    q: str | None = Query(default=None, max_length=100),
    entity_type: str | None = Query(default=None, max_length=40),
    action: str | None = Query(default=None, max_length=40),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    format: str | None = Query(default=None, pattern="^(csv)$"),
):
    query = select(AuditLog)
    if q:
        like = f"%{q}%"
        query = query.where(or_(AuditLog.summary.ilike(like), AuditLog.user_email.ilike(like)))
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if action:
        query = query.where(AuditLog.action == action)
    if date_from:
        query = query.where(AuditLog.at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.where(AuditLog.at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = ctx.db.execute(query.order_by(AuditLog.id.desc()).limit(limit if not format else 100000)
                          .offset(offset if not format else 0)).scalars().all()
    if format == "csv":
        return csv_response("audit-log.csv", ["id", "at (UTC)", "user", "ip", "action", "entity", "entity id", "summary"],
                            [[r.id, r.at.isoformat(), r.user_email, r.ip, r.action, r.entity_type, r.entity_id,
                              r.summary] for r in rows])
    return {"items": [AuditOut.model_validate(r) for r in rows], "total": total}


@router.get("/audit/verify")
def audit_verify(ctx: Ctx = Depends(require("audit:read"))):
    return verify_chain(ctx.db)
