"""Sign-in, sessions, MFA and password changes.

Sessions are server-side rows; the browser holds a random token in an
HttpOnly, SameSite=Strict cookie and we store only its SHA-256. Each session
also has a CSRF token that unsafe requests must echo in X-CSRF-Token.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from zeroklip.config import get_settings
from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import User, UserSession
from zeroklip.security import totp
from zeroklip.security.passwords import dummy_verify, hash_password, password_problem, verify_password
from zeroklip.services.audit import Actor, record

LOCK_THRESHOLD = 5
LOCK_MINUTES = 15
GENERIC_FAILURE = "Email or password is incorrect, or the account is temporarily locked"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def create_session(db: Session, user: User, ip: str | None, user_agent: str | None,
                   mfa_pending: bool = False) -> tuple[str, UserSession]:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session = UserSession(
        token_hash=_hash_token(token), user_id=user.id, csrf_token=secrets.token_urlsafe(24),
        epoch=user.session_epoch, mfa_pending=mfa_pending, created_at=now, last_seen_at=now,
        expires_at=now + timedelta(hours=settings.session_max_hours), ip=ip,
        user_agent=(user_agent or "")[:300],
    )
    db.add(session)
    db.flush()
    return token, session


def authenticate(db: Session, email: str, password: str, ip: str | None,
                 user_agent: str | None) -> tuple[str, UserSession, User]:
    email = (email or "").strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    now = utcnow()
    anonymous = Actor(user_id=None, email=email[:200] or None, ip=ip)
    if user is None or not user.is_active:
        dummy_verify(password or "")
        record(db, anonymous, "login_failed", "user", None, "Failed sign-in (unknown or inactive account)")
        raise Invalid(GENERIC_FAILURE)
    if user.locked_until and user.locked_until > now:
        dummy_verify(password or "")
        record(db, anonymous, "login_failed", "user", user.id, "Sign-in refused: account locked")
        raise Invalid(GENERIC_FAILURE)
    if not verify_password(password or "", user.password_hash):
        user.failed_logins += 1
        summary = "Failed sign-in (wrong password)"
        if user.failed_logins >= LOCK_THRESHOLD:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            summary = f"Account locked for {LOCK_MINUTES} minutes after {LOCK_THRESHOLD} failed sign-ins"
        record(db, anonymous, "login_failed", "user", user.id, summary)
        raise Invalid(GENERIC_FAILURE)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    token, session = create_session(db, user, ip, user_agent, mfa_pending=user.mfa_enabled)
    record(db, Actor(user.id, user.email, user.role, ip), "login", "user", user.id,
           "Signed in" + (" (MFA code required)" if user.mfa_enabled else ""))
    return token, session, user


def resolve(db: Session, token: str | None) -> tuple[UserSession, User] | None:
    if not token or len(token) > 100:
        return None
    session = db.execute(select(UserSession).where(UserSession.token_hash == _hash_token(token))).scalar_one_or_none()
    if session is None or session.revoked_at is not None:
        return None
    now = utcnow()
    settings = get_settings()
    if session.expires_at <= now or session.last_seen_at + timedelta(minutes=settings.session_idle_minutes) <= now:
        return None
    user = db.get(User, session.user_id)
    if user is None or not user.is_active or user.session_epoch != session.epoch:
        return None
    return session, user


def touch(db: Session, session: UserSession) -> None:
    """Slide the idle timeout (at most once a minute, to keep writes down)."""
    now = utcnow()
    if (now - session.last_seen_at).total_seconds() > 60:
        db.execute(update(UserSession).where(UserSession.id == session.id).values(last_seen_at=now))


def logout(db: Session, session: UserSession, actor: Actor) -> None:
    session.revoked_at = utcnow()
    record(db, actor, "logout", "user", session.user_id, "Signed out")


def verify_mfa(db: Session, session: UserSession, user: User, code: str, actor: Actor) -> None:
    if not session.mfa_pending:
        raise Conflict("This session does not need an MFA code")
    if not user.mfa_secret:
        raise Conflict("MFA is not set up for this account")
    step = totp.verify(user.mfa_secret, code, user.mfa_last_step)
    if step is None:
        user.failed_logins += 1
        if user.failed_logins >= LOCK_THRESHOLD:
            user.locked_until = utcnow() + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            session.revoked_at = utcnow()
        record(db, actor, "mfa_failed", "user", user.id, "Wrong MFA code")
        raise Invalid("That code is not valid. Use the current code from your authenticator app.")
    user.mfa_last_step = step
    user.failed_logins = 0
    session.mfa_pending = False
    record(db, actor, "mfa_ok", "user", user.id, "MFA code accepted")


def begin_mfa_setup(db: Session, user: User, actor: Actor) -> dict:
    if user.mfa_enabled:
        raise Conflict("MFA is already on; turn it off first to set up a new device")
    secret = totp.new_secret()
    user.mfa_secret = secret
    record(db, actor, "mfa_setup", "user", user.id, "Started MFA set-up")
    return {"secret": secret, "uri": totp.provisioning_uri(secret, user.email)}


def enable_mfa(db: Session, user: User, code: str, actor: Actor) -> None:
    if not user.mfa_secret:
        raise Conflict("Start MFA set-up first")
    step = totp.verify(user.mfa_secret, code, user.mfa_last_step)
    if step is None:
        raise Invalid("That code is not valid; check your device's clock and try the current code")
    user.mfa_last_step = step
    user.mfa_enabled = True
    record(db, actor, "mfa_enabled", "user", user.id, "Turned on MFA")


def disable_mfa(db: Session, user: User, password: str, actor: Actor) -> None:
    if not verify_password(password, user.password_hash):
        raise Invalid("Password is incorrect")
    user.mfa_enabled = False
    user.mfa_secret = None
    user.mfa_last_step = None
    record(db, actor, "mfa_disabled", "user", user.id, "Turned off MFA")


def change_password(db: Session, user: User, current: str, new: str, actor: Actor) -> None:
    if not verify_password(current, user.password_hash):
        raise Invalid("Current password is incorrect")
    if current == new:
        raise Invalid("Choose a new password that differs from the current one")
    problem = password_problem(new, user.email, user.full_name)
    if problem:
        raise Invalid(problem)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.password_changed_at = utcnow()
    user.session_epoch += 1  # signs out every session, including this one
    record(db, actor, "password_changed", "user", user.id, "Changed password (all sessions signed out)")


def admin_reset_password(db: Session, user_id: int, temporary: str, actor: Actor) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    problem = password_problem(temporary, user.email, user.full_name)
    if problem:
        raise Invalid(problem)
    user.password_hash = hash_password(temporary)
    user.must_change_password = True
    user.session_epoch += 1
    user.locked_until = None
    user.failed_logins = 0
    record(db, actor, "password_reset", "user", user.id, f"Reset the password of {user.email}")
    return user


def admin_reset_mfa(db: Session, user_id: int, actor: Actor) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    user.mfa_enabled = False
    user.mfa_secret = None
    user.mfa_last_step = None
    user.session_epoch += 1
    record(db, actor, "mfa_reset", "user", user.id, f"Reset MFA for {user.email}")
    return user


def update_user(db: Session, user_id: int, actor: Actor, *, full_name: str | None = None,
                role: str | None = None, is_active: bool | None = None) -> User:
    from zeroklip.security.rbac import ROLES

    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    changed = []
    if user.id == actor.user_id and ((role is not None and role != user.role) or is_active is False):
        raise Forbidden("You cannot change your own role or deactivate yourself")
    if role is not None and role != user.role:
        if role not in ROLES:
            raise Invalid(f"Unknown role {role}")
        if user.role == "admin" and _active_admins(db) <= 1:
            raise Conflict("Keep at least one active administrator")
        user.role = role
        user.session_epoch += 1
        changed.append("role")
    if is_active is not None and is_active != user.is_active:
        if not is_active and user.role == "admin" and _active_admins(db) <= 1:
            raise Conflict("Keep at least one active administrator")
        user.is_active = is_active
        user.session_epoch += 1
        changed.append("is_active")
    if full_name is not None and full_name.strip() and full_name.strip() != user.full_name:
        user.full_name = full_name.strip()
        changed.append("full_name")
    if changed:
        record(db, actor, "update", "user", user.id, f"Updated user {user.email}", {"changed": changed,
               "role": user.role, "is_active": user.is_active})
    return user


def _active_admins(db: Session) -> int:
    return len(db.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True))).all())


def unlock(db: Session, user_id: int, actor: Actor) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    user.locked_until = None
    user.failed_logins = 0
    record(db, actor, "unlock", "user", user.id, f"Unlocked {user.email}")
    return user


def purge_expired_sessions(db: Session, older_than: datetime | None = None) -> int:
    cutoff = older_than or utcnow() - timedelta(days=30)
    rows = db.execute(select(UserSession).where(UserSession.expires_at < cutoff)).scalars().all()
    for row in rows:
        db.delete(row)
    return len(rows)
