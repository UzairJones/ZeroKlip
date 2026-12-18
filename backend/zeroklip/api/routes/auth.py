from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from zeroklip.api.common import Model
from zeroklip.api.deps import SESSION_COOKIE, Ctx, client_ip, get_db, signed_in_any, signed_in_mfa_done
from zeroklip.config import get_settings
from zeroklip.errors import DomainError
from zeroklip.models import Company
from zeroklip.security.rbac import ROLES, permissions_for
from zeroklip.security.ratelimit import SlidingWindowLimiter
from zeroklip.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])
_limiter: SlidingWindowLimiter | None = None


def limiter() -> SlidingWindowLimiter:
    global _limiter
    if _limiter is None:
        _limiter = SlidingWindowLimiter(get_settings().login_attempts_per_minute, 60)
    return _limiter


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class MfaIn(BaseModel):
    code: str = Field(max_length=10)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)


class MeOut(Model):
    id: int
    email: str
    full_name: str
    role: str
    role_label: str
    permissions: list[str]
    mfa_enabled: bool
    mfa_pending: bool
    must_change_password: bool
    mfa_setup_required: bool
    csrf_token: str
    last_login_at: datetime | None
    company_name: str | None


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, secure=settings.cookie_secure, samesite="strict",
        max_age=settings.session_max_hours * 3600, path="/",
    )


def _me(ctx: Ctx) -> MeOut:
    company = ctx.db.get(Company, 1)
    return MeOut(
        id=ctx.user.id, email=ctx.user.email, full_name=ctx.user.full_name, role=ctx.user.role,
        role_label=ROLES[ctx.user.role]["label"], permissions=sorted(permissions_for(ctx.user.role)),
        mfa_enabled=ctx.user.mfa_enabled, mfa_pending=ctx.session.mfa_pending,
        must_change_password=ctx.user.must_change_password,
        mfa_setup_required=bool(company and company.require_mfa and not ctx.user.mfa_enabled),
        csrf_token=ctx.session.csrf_token, last_login_at=ctx.user.last_login_at,
        company_name=company.trading_name or company.legal_name if company else None,
    )


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request) or "unknown"
    if not limiter().allow(ip):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts; wait a minute and try again")
    try:
        token, session, user = auth.authenticate(db, body.email, body.password, ip,
                                                 request.headers.get("user-agent"))
    except DomainError as exc:
        db.commit()  # keep the failed-attempt counter and audit entry
        raise HTTPException(status_code=401, detail=exc.message) from None
    db.commit()
    _set_cookie(response, token)
    from zeroklip.services.audit import Actor

    ctx = Ctx(db=db, user=user, session=session, actor=Actor(user.id, user.email, user.role, ip), request=request)
    return _me(ctx)


@router.post("/mfa/verify", response_model=MeOut)
def mfa_verify(body: MfaIn, ctx: Ctx = Depends(signed_in_any)):
    if not limiter().allow(f"mfa:{ctx.user.id}"):
        raise HTTPException(status_code=429, detail="Too many attempts; wait a minute")
    try:
        auth.verify_mfa(ctx.db, ctx.session, ctx.user, body.code, ctx.actor)
    except DomainError as exc:
        ctx.db.commit()
        raise HTTPException(status_code=401, detail=exc.message) from None
    ctx.db.commit()
    return _me(ctx)


@router.get("/me", response_model=MeOut)
def me(ctx: Ctx = Depends(signed_in_any)):
    return _me(ctx)


@router.post("/logout", status_code=204)
def logout(response: Response, ctx: Ctx = Depends(signed_in_any)):
    auth.logout(ctx.db, ctx.session, ctx.actor)
    ctx.db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.status_code = 204
    return response


@router.post("/change-password", response_model=MeOut)
def change_password(body: PasswordChangeIn, request: Request, response: Response,
                    ctx: Ctx = Depends(signed_in_mfa_done)):
    auth.change_password(ctx.db, ctx.user, body.current_password, body.new_password, ctx.actor)
    token, session = auth.create_session(ctx.db, ctx.user, ctx.actor.ip, request.headers.get("user-agent"))
    ctx.db.commit()
    _set_cookie(response, token)
    ctx.session = session
    return _me(ctx)


@router.post("/mfa/setup")
def mfa_setup(ctx: Ctx = Depends(signed_in_mfa_done)):
    result = auth.begin_mfa_setup(ctx.db, ctx.user, ctx.actor)
    ctx.db.commit()
    return result


@router.post("/mfa/enable", response_model=MeOut)
def mfa_enable(body: MfaIn, ctx: Ctx = Depends(signed_in_mfa_done)):
    auth.enable_mfa(ctx.db, ctx.user, body.code, ctx.actor)
    ctx.db.commit()
    return _me(ctx)


@router.post("/mfa/disable", response_model=MeOut)
def mfa_disable(body: PasswordIn, ctx: Ctx = Depends(signed_in_mfa_done)):
    company = ctx.db.get(Company, 1)
    if company and company.require_mfa:
        raise HTTPException(status_code=409, detail="Your company requires MFA; it cannot be turned off")
    auth.disable_mfa(ctx.db, ctx.user, body.password, ctx.actor)
    ctx.db.commit()
    return _me(ctx)
