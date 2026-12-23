"""Runtime settings, read from ZEROKLIP_* environment variables.

Nothing here has an insecure default for production: cookies are Secure unless
ZEROKLIP_COOKIE_SECURE=false is set (only for http://localhost development), the
OpenAPI docs are off unless ZEROKLIP_API_DOCS=true, and there is no default password.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
FROZEN = getattr(sys, "frozen", False)  # running from the packaged desktop app (desktop/zeroklip.spec)
REPO_DIR = BACKEND_DIR if FROZEN else BACKEND_DIR.parent


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(value: str | None, default: int, minimum: int, maximum: int) -> int:
    if value is None or value.strip() == "":
        return default
    number = int(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"value {number} must be between {minimum} and {maximum}")
    return number


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_url: str
    data_key: str | None
    cookie_secure: bool
    session_idle_minutes: int
    session_max_hours: int
    api_docs: bool
    max_upload_mb: int
    max_request_mb: int
    bcrypt_rounds: int
    trusted_proxies: tuple[str, ...]
    frontend_dist: Path
    scheduler: bool
    login_attempts_per_minute: int
    host: str
    port: int

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def attachments_dir(self) -> Path:
        return self.data_dir / "attachments"

    @property
    def key_file(self) -> Path:
        return self.data_dir / "data.key"

    def with_overrides(self, **kwargs) -> "Settings":
        return replace(self, **kwargs)


def desktop_data_dir(env: dict[str, str]) -> Path:
    """Where the desktop app keeps its data: the user's own profile. On Windows the local part of it, which
    is not synced to a server or to OneDrive (a synced SQLite database gets corrupted)."""
    home = Path.home()
    if sys.platform == "win32":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "ZeroKlip"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "ZeroKlip"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "zeroklip"


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    default_data_dir = desktop_data_dir(env) if FROZEN else BACKEND_DIR / "data"
    data_dir = Path(env.get("ZEROKLIP_DATA_DIR") or default_data_dir).resolve()
    database_url = env.get("ZEROKLIP_DATABASE_URL") or f"sqlite:///{(data_dir / 'finance.db').as_posix()}"
    proxies = tuple(p.strip() for p in env.get("ZEROKLIP_TRUSTED_PROXIES", "").split(",") if p.strip())
    return Settings(
        data_dir=data_dir,
        database_url=database_url,
        data_key=env.get("ZEROKLIP_DATA_KEY") or None,
        cookie_secure=_bool(env.get("ZEROKLIP_COOKIE_SECURE"), True),
        session_idle_minutes=_int(env.get("ZEROKLIP_SESSION_IDLE_MINUTES"), 30, 5, 240),
        session_max_hours=_int(env.get("ZEROKLIP_SESSION_MAX_HOURS"), 12, 1, 24),
        api_docs=_bool(env.get("ZEROKLIP_API_DOCS"), False),
        max_upload_mb=_int(env.get("ZEROKLIP_MAX_UPLOAD_MB"), 10, 1, 50),
        max_request_mb=_int(env.get("ZEROKLIP_MAX_REQUEST_MB"), 12, 1, 60),
        bcrypt_rounds=_int(env.get("ZEROKLIP_BCRYPT_ROUNDS"), 12, 4, 15),
        trusted_proxies=proxies,
        frontend_dist=Path(env.get("ZEROKLIP_FRONTEND_DIST") or (REPO_DIR / "frontend" / "dist")).resolve(),
        scheduler=_bool(env.get("ZEROKLIP_SCHEDULER"), True),
        login_attempts_per_minute=_int(env.get("ZEROKLIP_LOGIN_ATTEMPTS_PER_MINUTE"), 10, 1, 1000),
        host=env.get("ZEROKLIP_HOST", "127.0.0.1"),
        port=_int(env.get("ZEROKLIP_PORT"), 8000, 1, 65535),
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def set_settings(settings: Settings) -> None:
    global _settings
    _settings = settings
