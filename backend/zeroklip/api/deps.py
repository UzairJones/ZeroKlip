"""Request context: database session, signed-in user, permission checks, CSRF."""
from __future__ import annotations

import hmac
import ipaddress
from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from zeroklip.config import get_settings
from zeroklip.db import new_session, session_scope
from zeroklip.db.types import utcnow
from zeroklip.models import Company, User, UserSession
from zeroklip.security.rbac import PERMISSIONS, has_permission
from zeroklip.services import auth
from zeroklip.services.audit import Actor

SESSION_COOKIE = "zeroklip_session"
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    trusted = get_settings().trusted_proxies
    if peer and trusted and peer in trusted:
        forwarded = request.headers.get("x-forwarded-for", "")
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        while hops:
            candidate = hops.pop()
            if candidate not in trusted:
                try:
                    return str(ipaddress.ip_address(candidate))
                except ValueError:
                    return peer
    return peer


def get_db(request: Request):
    db = new_session(write=request.method in UNSAFE_METHODS)
    try:
        yield db
    finally:
        db.close()


@dataclass
class Ctx:
    db: Session
    user: User
    session: UserSession
    actor: Actor
    request: Request

    def can(self, permission: str) -> bool:
        return has_permission(self.user.role, permission)


def _touch(request: Request, db: Session, session: UserSession) -> None:
    if (utcnow() - session.last_seen_at).total_seconds() <= 60:
        return
    if request.method in UNSAFE_METHODS:
        auth.touch(db, session)
    else:  # read requests hold a read snapshot; update from a separate short transaction
        with session_scope(write=True) as other:
            other.execute(update(UserSession).where(UserSession.id == session.id).values(last_seen_at=utcnow()))


def _signed_in(request: Request, db: Session) -> Ctx:
    resolved = auth.resolve(db, request.cookies.get(SESSION_COOKIE))
    if resolved is None:
        raise HTTPException(status_code=401, detail="Not signed in, or the session has expired")
    session, user = resolved
    if request.method in UNSAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, session.csrf_token):
            raise HTTPException(status_code=403, detail="Missing or invalid CSRF token")
    _touch(request, db, session)
    actor = Actor(user_id=user.id, email=user.email, role=user.role, ip=client_ip(request))
    return Ctx(db=db, user=user, session=session, actor=actor, request=request)


def _blocked(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=403, detail={"code": code, "message": message})


def require(permission: str | None) -> Callable[..., Ctx]:
    """Dependency: signed in, past MFA and forced password change, and holding `permission`."""
    if permission is not None and permission not in PERMISSIONS:
        raise ValueError(f"unknown permission {permission}")

    def dependency(request: Request, db: Session = Depends(get_db)) -> Ctx:
        ctx = _signed_in(request, db)
        if ctx.session.mfa_pending:
            raise _blocked("mfa_required", "Enter the code from your authenticator app")
        if ctx.user.must_change_password:
            raise _blocked("password_change_required", "Change your password before continuing")
        company = db.get(Company, 1)
        if company is not None and company.require_mfa and not ctx.user.mfa_enabled:
            raise _blocked("mfa_setup_required", "Your company requires MFA: set it up under My account")
        if permission is not None and not ctx.can(permission):
            raise HTTPException(status_code=403, detail="You do not have permission to do this")
        return ctx

    dependency.zeroklip_permission = permission  # type: ignore[attr-defined]
    return dependency


def signed_in_any(request: Request, db: Session = Depends(get_db)) -> Ctx:
    """Signed in, even if MFA is pending or a password change is due (auth endpoints only)."""
    return _signed_in(request, db)


signed_in_any.zeroklip_permission = "self"  # type: ignore[attr-defined]


def signed_in_mfa_done(request: Request, db: Session = Depends(get_db)) -> Ctx:
    ctx = _signed_in(request, db)
    if ctx.session.mfa_pending:
        raise _blocked("mfa_required", "Enter the code from your authenticator app")
    return ctx


signed_in_mfa_done.zeroklip_permission = "self"  # type: ignore[attr-defined]
