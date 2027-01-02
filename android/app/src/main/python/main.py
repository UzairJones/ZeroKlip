"""ZeroKlip on a phone: the same engine and the same pages as in the Windows app, without a server.

Nothing listens on a network port here. The pages' requests are answered inside the app (see answer), and the cookie with the sign-in
stays on this side, where the pages can't read it. The books are in the app's own folder, which no other app can open.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
import zipfile
from contextlib import closing
from http.cookies import SimpleCookie
from logging.handlers import RotatingFileHandler
from pathlib import Path

from zeroklip import __version__, config

log = logging.getLogger("zeroklip.phone")

COOKIE = "zeroklip_session"
LARGEST = 4 * 1024 ** 3         # of an unpacked backup
phone: "Phone | None" = None


def start(folder: str) -> None:
    """Called once, before anything else. Opens the books, or finds that there are none yet."""
    global phone
    home = Path(folder)
    _log(home / "logs")
    # The database migrations have to be real files, and a package on a phone has none
    config.BACKEND_DIR = _unpack(Path(__file__).with_name("migrations.zip"), home / "engine")
    phone = Phone(home)
    phone.start()


class Phone:
    def __init__(self, home: Path):
        self.home, self.books = home, home / "books"
        self.view, self.message = "loading", ""
        self._settings = self._app = self._loop = None
        self._new = False                       # the books were made just now, so the key may be saved without signing in
        self._jar = home / "session"
        self._cookie = self._jar.read_text(encoding="ascii") if self._jar.is_file() else ""

    def start(self) -> None:
        from zeroklip import desktop

        try:
            shutil.rmtree(self._waiting(), ignore_errors=True)
            self._settings = settings_for(self.books)
            if desktop.prepare(self._settings):
                self._serve()
                self.view = "app"
            else:
                self.view = "setup"
        except Exception as exc:
            log.exception("start-up failed")
            self.view, self.message = "error", str(exc) if isinstance(exc, desktop.StartupProblem) else f"{type(exc).__name__}: {exc}"

    def _waiting(self) -> Path:
        return self.home / "books.new"

    def _serve(self) -> None:
        from zeroklip.main import create_app
        from zeroklip.services import scheduler

        self._app = create_app(self._settings, start_scheduler=False)
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, name="zeroklip-engine", daemon=True).start()
        scheduler.start()                       # recurring invoices, while the app is open

    # ------------------------------------------------------------ the pages' requests

    def answer(self, method: str, address: str, headers: dict[str, str], body: bytes) -> tuple[int, list[tuple[str, str]], bytes]:
        if self._app is None or self._loop is None:
            return 503, [("content-type", "application/json")], b'{"detail":"ZeroKlip is still starting"}'
        status, answered, data = asyncio.run_coroutine_threadsafe(self._run(method, address, headers, body), self._loop).result()
        kept = []
        for name, value in answered:
            if name == "set-cookie":
                self._keep(value)
            else:
                kept.append((name, value))
        return status, kept, data

    async def _run(self, method: str, address: str, headers: dict[str, str], body: bytes):
        path, _, query = address.partition("?")
        from urllib.parse import unquote

        sent = [(b"host", b"127.0.0.1"), (b"content-length", str(len(body)).encode())]
        sent += [(name.lower().encode("latin-1"), value.encode("latin-1")) for name, value in headers.items() if name.lower() in PASSED]
        if self._cookie:
            sent.append((b"cookie", f"{COOKIE}={self._cookie}".encode("ascii")))
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": method, "scheme": "http", "path": unquote(path),
                 "raw_path": path.encode("latin-1", "replace"), "query_string": query.encode("latin-1", "replace"), "root_path": "", "headers": sent, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80)}
        given, status, answered, parts = False, 500, [], []

        async def receive() -> dict:
            nonlocal given
            if not given:
                given = True
                return {"type": "http.request", "body": body, "more_body": False}
            await asyncio.Event().wait()        # the pages never hang up
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            nonlocal status, answered
            if message["type"] == "http.response.start":
                status, answered = message["status"], [(name.decode("latin-1").lower(), value.decode("latin-1")) for name, value in message.get("headers", [])]
            elif message["type"] == "http.response.body":
                parts.append(message.get("body", b""))

        try:
            await self._app(scope, receive, send)
        except Exception:
            log.exception("%s %s failed", method, path)
            if not parts:
                return 500, [("content-type", "application/json")], b'{"detail":"Something went wrong. The details are in the log of the app."}'
        return status, answered, b"".join(parts)

    def _keep(self, line: str) -> None:
        """The cookie with the sign-in, kept as a browser would, in the app's own folder."""
        cookie = SimpleCookie(line).get(COOKIE)
        if cookie is None:
            return
        self._cookie = "" if cookie["max-age"] == "0" or not cookie.value else cookie.value
        if not self._cookie:
            self._jar.unlink(missing_ok=True)
            return
        with os.fdopen(os.open(self._jar, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as file:
            file.write(self._cookie)

    def may_export(self) -> bool:
        """Only an administrator who is signed in may take the books or the key off the phone."""
        if self._new:
            return True
        status, _, data = self.answer("GET", "/api/v1/auth/me", {}, b"")
        me = json.loads(data) if status == 200 else {}
        return bool(me) and "users:manage" in me["permissions"] and not (me["mfa_pending"] or me["must_change_password"] or me["mfa_setup_required"])

    # ------------------------------------------------------------ what else the pages ask

    def state(self) -> dict:
        return {"view": self.view, "message": self.message}

    def setup(self, form: dict) -> dict:
        from zeroklip import desktop

        if self.view != "setup":
            return {"error": "There are books on this phone already."}
        try:
            error = desktop.create_company(form if isinstance(form, dict) else {})
        except Exception:
            log.exception("set-up failed")
            error = "Your books could not be made. Close ZeroKlip and open it again."
        if not error:
            self._new = True
            self._serve()
            self.view = "app"
        return {"error": error}

    def opened(self) -> None:
        """The set-up is over."""
        self._new = False

    def restore(self, archive: str, key: str) -> dict:
        """Puts a backup in place, when there are no books on this phone yet. Nothing changes unless all of it is right."""
        if self.view != "setup":
            return {"error": "There are books on this phone already."}
        from zeroklip import db

        new = self._waiting()
        try:
            warning = _restored(Path(archive), str(key), new)
            db.get_engine().dispose()
            shutil.rmtree(self.books, ignore_errors=True)       # a company was never made in it
            new.rename(self.books)
            self.start()
            return {"error": self.message or None, "warning": warning}
        except Wrong as exc:
            return {"error": str(exc)}
        except Exception:
            log.exception("restoring failed")
            return {"error": "This backup could not be read. Nothing was changed."}
        finally:
            shutil.rmtree(new, ignore_errors=True)
            if self.view == "setup":
                db.init_engine(self._settings.database_url)     # back to the phone's own, still without a company

    def backup(self, file: str) -> bool:
        from zeroklip.services import schema

        if not self.may_export():
            return False
        schema.backup(self._settings, Path(file))
        return True

    def key(self) -> str:
        return str(self._settings.key_file) if self.may_export() and self._settings.key_file.is_file() else ""

    def forgotten(self, email: str, password: str) -> dict:
        """A new password for someone who forgot it. The app asks for the phone's screen lock before this."""
        from sqlalchemy import select

        from zeroklip.db import session_scope
        from zeroklip.errors import DomainError
        from zeroklip.models import User
        from zeroklip.services import auth
        from zeroklip.services.audit import Actor

        if self.view != "app":
            return {"done": False, "error": "There are no books on this phone yet."}
        try:
            with session_scope() as db:
                user = db.execute(select(User).where(User.email == str(email).lower())).scalar_one_or_none()
                if user is None:
                    return {"done": False, "error": "Nobody signs in with that email here."}
                auth.admin_reset_password(db, user.id, str(password), Actor.system("phone"))
                user.must_change_password = False       # it was chosen just now, by the one who will use it
        except DomainError as exc:
            return {"done": False, "error": exc.message}
        return {"done": True, "error": None}

    def saved(self, what: str) -> None:
        """A backup or the key has reached the place that the user chose."""
        times = self._times()
        times[what] = int(time.time())
        (self.home / "saved.json").write_text(json.dumps(times), encoding="utf-8")

    def _times(self) -> dict:
        file = self.home / "saved.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}

    def about(self) -> dict:
        times = self._times()
        return {"backup": times.get("backup"), "key": times.get("key")}


PASSED = {"accept", "accept-language", "content-type", "user-agent", "x-csrf-token"}


class Wrong(Exception):
    """Something about a backup that the user can do something about."""


def settings_for(folder: Path) -> config.Settings:
    """As the Windows app has them: one person, one device, and no address to reach it on."""
    return config.load_settings({"ZEROKLIP_DATA_DIR": str(folder)}).with_overrides(cookie_secure=False, trusted_proxies=(), api_docs=False)


def _restored(archive: Path, key: str, folder: Path) -> str | None:
    """Unpacks a backup into a folder of its own and checks it. Returns what to warn about, if anything."""
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, select

    from zeroklip import db
    from zeroklip.db.types import EncryptedText
    from zeroklip.models import Base, Company
    from zeroklip.security import crypto
    from zeroklip.services import schema
    from zeroklip.services.audit import verify_chain

    try:
        secret = crypto.decode_key(key)
    except ValueError:
        raise Wrong("That is not an encryption key of ZeroKlip. It is a small file called zeroklip-data.key or data.key.") from None
    try:
        with zipfile.ZipFile(archive) as packed:
            if "finance.db" not in packed.namelist():
                raise Wrong("That is not a backup of ZeroKlip. Choose the .zip file that ZeroKlip saved.")
            size = sum(entry.file_size for entry in packed.infolist())
    except zipfile.BadZipFile:
        raise Wrong("That is not a backup of ZeroKlip. Choose the .zip file that ZeroKlip saved.") from None
    if size > LARGEST or size * 2 > shutil.disk_usage(folder.parent).free:
        raise Wrong("There is not enough free space on this phone for that backup.")

    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    settings = settings_for(folder)
    schema.restore(settings, archive)
    try:
        with closing(sqlite3.connect(schema.sqlite_path(settings))) as raw:
            if raw.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise Wrong("That backup is damaged. Try an older one.")
    except sqlite3.DatabaseError:
        raise Wrong("That backup is damaged. Try an older one.") from None

    engine = create_engine(settings.database_url)
    try:
        current = schema.current_revision(engine)
    finally:
        engine.dispose()
    known = {script.revision for script in ScriptDirectory.from_config(schema.alembic_config(settings.database_url)).walk_revisions()}
    if current not in known:
        raise Wrong("That backup was made by a newer ZeroKlip. Update this app first.")

    with os.fdopen(os.open(settings.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as file:
        file.write(key.strip() + "\n")
    before = crypto._cipher
    try:
        crypto.configure(secret)
        db.init_engine(settings.database_url)
        schema.upgrade(settings.database_url)
        with db.session_scope(write=False) as session:
            if session.execute(select(Company.id)).first() is None:
                raise Wrong("There is no company in that backup.")
            for table in Base.metadata.sorted_tables:
                for column in table.columns:
                    if isinstance(column.type, EncryptedText):
                        try:
                            session.execute(select(column).where(column.is_not(None)).limit(1)).first()
                        except Exception:
                            raise Wrong("That key does not belong to this backup. Choose the key that was saved with the same books.") from None
            checked = verify_chain(session)
    finally:
        db.get_engine().dispose()
        if before is not None:
            crypto._cipher = before
    return None if checked["ok"] else "The audit trail in this backup is broken: " + checked["reason"] + ". Someone may have changed it outside ZeroKlip."


def call(name: str, given: str) -> str:
    """One question from the app or its pages, answered as JSON."""
    if name not in ASKED:
        raise ValueError(f"no such question: {name[:40]!r}")
    return json.dumps(getattr(phone, name)(*json.loads(given)))


ASKED = frozenset("state setup opened restore backup key forgotten saved about".split())


def answer(method: str, address: str, headers: str, body) -> tuple[int, str, bytes]:
    """One request of the pages. Called by the app for everything under /api/."""
    status, answered, data = phone.answer(method, address, json.loads(headers), bytes(body) if body is not None else b"")
    return status, json.dumps(answered), data


def _unpack(packed: Path, folder: Path) -> Path:
    """Unpacks the migrations once for every version of them."""
    mark, stamp = folder / "unpacked", f"{__version__} {packed.stat().st_size}"
    if not mark.is_file() or mark.read_text(encoding="utf-8") != stamp:
        shutil.rmtree(folder, ignore_errors=True)
        with zipfile.ZipFile(packed) as file:
            file.extractall(folder)
        mark.write_text(stamp, encoding="utf-8")
    return folder


def _log(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "phone.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler, logging.StreamHandler()], force=True)
    for noisy in ("alembic.runtime.plugins", "fontTools"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
