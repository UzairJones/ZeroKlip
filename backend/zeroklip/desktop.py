"""ZeroKlip in a window of its own, for use on one computer: python -m zeroklip.desktop

The same API and web app as `zeroklip serve`, on a loopback address that only this computer can reach,
shown in a native window (WebView2 on Windows). What differs from a server installation:

- the data lives in the user's profile (config.desktop_data_dir), not next to the code;
- the first start asks for the company and the administrator instead of `zeroklip init`. The form talks to
  Python through the window's own bridge, so there is never an unauthenticated set-up address to call;
- the session cookie is not marked Secure, because the traffic is plain http that never leaves the computer;
- the database is backed up before a new version upgrades it;
- its windows only show ZeroKlip's own pages, because every page in the main one can call that bridge.
"""
from __future__ import annotations

import logging
import os
import shutil
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime
from html import escape
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit

from zeroklip import __version__
from zeroklip.config import Settings, desktop_data_dir, load_settings

log = logging.getLogger("zeroklip.desktop")

TITLE = "ZeroKlip"
HOST = "127.0.0.1"
PORT = 47615  # preferred, so the theme and menu choices (stored per address) survive a restart
PAGE = Path(__file__).with_name("desktop.html")
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"


class StartupProblem(Exception):
    """Something the user can fix; the message is shown to them as it is."""


def desktop_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    env.setdefault("ZEROKLIP_DATA_DIR", str(desktop_data_dir(env)))
    return load_settings(env).with_overrides(cookie_secure=False, host=HOST, trusted_proxies=(), api_docs=False)


# ---------------------------------------------------------------- database

def prepare(settings: Settings) -> bool:
    """Open (or create) the database and bring it up to date. True if it already holds a company."""
    from sqlalchemy import select

    from zeroklip.db import session_scope
    from zeroklip.main import configure_runtime
    from zeroklip.models import Company
    from zeroklip.services import schema

    exists = not settings.is_sqlite or schema.sqlite_path(settings).exists()
    if exists and not settings.data_key and not settings.key_file.exists():
        # Making a new key here would leave every encrypted ID, tax and bank number unreadable for good.
        raise StartupProblem(f"The encryption key is missing. Put your saved copy of data.key back in "
                             f"{settings.data_dir} and start ZeroKlip again.")
    configure_runtime(settings, create_key=not exists)
    if exists and settings.is_sqlite:
        backup_before_upgrade(settings)
    schema.upgrade(settings.database_url)
    with session_scope(write=False) as db:
        return db.execute(select(Company.id)).first() is not None


def backup_before_upgrade(settings: Settings) -> Path | None:
    from zeroklip.db import get_engine
    from zeroklip.services import schema

    current = schema.current_revision(get_engine())
    if current is None or current == schema.head_revision(settings.database_url):
        return None
    path = schema.backup(settings, settings.data_dir / "backups")
    log.info("backed up to %s before upgrading the database", path)
    return path


def create_company(form: dict) -> str | None:
    """Create the company and the administrator from the set-up form. Returns a message if it can't."""
    from zeroklip.db import session_scope
    from zeroklip.errors import DomainError
    from zeroklip.sa import validators
    from zeroklip.services import setup

    text = {key: str(form.get(key) or "").strip()
            for key in ("company", "vat_number", "vat_category", "year_end_month", "name", "email")}
    password = str(form.get("password") or "")
    registered = bool(form.get("vat_registered"))
    if not text["name"]:
        return "Enter your name"
    problem = validators.email_problem(text["email"])
    if not text["email"] or problem:
        return problem or "Enter your email address"
    if registered:
        problem = validators.vat_number_problem(text["vat_number"])
        if problem:
            return problem
    if text["vat_category"] not in set("ABCDEF") or not text["year_end_month"].isdigit():
        return "Choose the VAT category and the financial year-end month"
    if password != str(form.get("repeat") or ""):
        return "The passwords do not match"
    company = {"legal_name": text["company"], "financial_year_end_month": int(text["year_end_month"]),
               "vat_registered": registered, "vat_number": text["vat_number"] if registered else None,
               "vat_category": text["vat_category"]}
    try:
        with session_scope() as db:
            setup.initialize(db, company=company, admin_email=text["email"], admin_name=text["name"],
                             admin_password=password)
    except DomainError as exc:
        return exc.message
    return None


# ---------------------------------------------------------------- server

def listen(preferred: int = PORT) -> socket.socket:
    """A loopback socket on the preferred port, or on any free one if another program has it."""
    for port in (preferred, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: nobody else may bind the same port on top of us
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
            return sock
        except OSError:
            sock.close()
    raise StartupProblem("No free network port on this computer")


class Server:
    """uvicorn on a background thread."""

    def __init__(self, settings: Settings):
        import uvicorn
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        from zeroklip.main import create_app

        app = create_app(settings)
        # A web page elsewhere can point its own name at 127.0.0.1 (DNS rebinding); only answer to ours.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST])
        self._socket = listen()
        self.url = f"http://{HOST}:{self._socket.getsockname()[1]}"
        self._server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, server_header=False,
                                                     proxy_headers=False, timeout_graceful_shutdown=5))
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [self._socket]},
                                        name="zeroklip-server", daemon=True)

    def start(self, timeout: float = 30) -> None:
        self._thread.start()
        deadline = time.monotonic() + timeout
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the server did not start")
            time.sleep(0.05)

    def stop(self) -> None:
        from zeroklip.db import get_engine

        self._server.should_exit = True
        self._thread.join(10)
        self._socket.close()
        get_engine().dispose()  # the last connection to close folds finance.db-wal back into finance.db


# ---------------------------------------------------------------- one window per data folder

class InstanceLock:
    """Held while ZeroKlip is open, so a second start finds the first one instead of running twice."""

    def __init__(self, path: Path):
        self._path = path
        self._file = None

    def acquire(self) -> bool:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self._path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    def release(self) -> None:
        if self._file is not None:
            self._file.close()  # closing the file drops the lock
            self._file = None


def focus_running_window() -> bool:
    """Bring the window of the ZeroKlip that is already open to the front (Windows only)."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, title, 64)
        user32.GetClassNameW(hwnd, kind, 64)
        # The class rules out an Explorer window showing a folder called ZeroKlip.
        if title.value == TITLE and kind.value.startswith("WindowsForms"):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(visit, 0)
    if not found:
        return False
    if user32.IsIconic(found[0]):
        user32.ShowWindow(found[0], 9)  # SW_RESTORE
    user32.SetForegroundWindow(found[0])
    return True


def tell(text: str, error: bool = False) -> None:
    """A message box, or a log line where there is none."""
    if sys.platform == "win32":
        import ctypes

        # MB_ICONERROR or MB_ICONINFORMATION, with MB_SETFOREGROUND
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, (0x10 if error else 0x40) | 0x10000)
    else:
        log.log(logging.ERROR if error else logging.INFO, text)


# ---------------------------------------------------------------- window

def page(state: str, message: str = "", icon: Path | None = None) -> str:
    """The page shown before the app itself: "loading", "setup" or "error"."""
    logo = icon.read_text(encoding="utf-8") if icon and icon.is_file() else ""
    html = PAGE.read_text(encoding="utf-8")
    for key, value in (("{{state}}", state), ("{{logo}}", logo), ("{{message}}", escape(message))):
        html = html.replace(key, value)
    return html


def is_app_file(path: object) -> bool:
    """Only this app's own API addresses open in a ZeroKlip window."""
    return (isinstance(path, str) and path.startswith("/api/v1/") and ".." not in path
            and "\\" not in path and path.isprintable())


def is_own_page(url: str, server_url: str | None) -> bool:
    """Whether an address belongs to this app's own server."""
    return server_url is not None and (url == server_url or url.startswith(server_url + "/"))


def open_in_browser(url: str) -> None:
    """Links to other sites open in the user's browser. Anything else, such as a program dropped on the window,
    would be started by Windows, so it is refused."""
    if urlsplit(url).scheme in ("http", "https"):
        webbrowser.open(url)
    else:
        log.warning("refused to open a %s: link", urlsplit(url).scheme)


class Bridge:
    """What the pages in the window may ask Python to do. Every public method here is callable from them."""

    def __init__(self, app: "DesktopApp"):
        self._app = app

    def setup(self, form: dict) -> dict:
        try:
            error = create_company(form if isinstance(form, dict) else {})
        except Exception:
            log.exception("set-up failed")
            error = f"Set-up failed. The details are in {self._app.log_file}"
        return {"error": error}

    def save_key(self) -> bool:
        return self._app.save_key()

    def open_app(self) -> None:
        # On its own thread, so this call is answered before the page that made it goes away
        threading.Thread(target=self._app.open_app, daemon=True).start()

    def open_file(self, path: str) -> None:
        self._app.open_file(path)


class DesktopApp:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.log_file = settings.data_dir / "logs" / "desktop.log"
        self.server: Server | None = None
        self.window = None
        self._icon = settings.frontend_dist / "favicon.svg"
        self._opening = threading.Lock()
        self._showing = False  # set while a page of our own, which has no address, is on its way to the window

    def run(self) -> None:
        import webview
        from webview.menu import Menu, MenuAction, MenuSeparator

        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["ALLOW_FILE_URLS"] = False
        menu = [
            Menu("File", [
                MenuAction("Back up now...", self.save_backup),
                MenuAction("Save a copy of the encryption key...", self.save_key),
                MenuAction("Open the data folder", self.open_data_folder),
                MenuSeparator(),
                MenuAction("Exit", lambda: self.window.destroy()),
            ]),
            Menu("View", [MenuAction("Back to the dashboard", self.reload)]),
            Menu("Help", [MenuAction("About ZeroKlip", self.about)]),
        ]
        self.window = webview.create_window(
            TITLE, html=page("loading", icon=self._icon), js_api=Bridge(self), width=1280, height=760,
            min_size=(900, 600), maximized=True, background_color="#08130e", text_select=True, menu=menu)
        self.window.events.closed += self._close_other_windows
        try:
            # private_mode off: the theme and the sign-in are kept, exactly as in a browser
            webview.start(self._start, private_mode=False, storage_path=str(self.settings.data_dir / "webview"))
        finally:
            if self.server is not None:
                self.server.stop()

    def _start(self) -> None:
        self.window.events.loaded.wait(20)
        self._enable_browser_keys()
        try:
            self._keep_to_own_pages(self.window)
            if prepare(self.settings):
                self.open_app()
            else:
                self._show("setup")
        except Exception as exc:
            self._failed(exc)

    def _failed(self, exc: Exception) -> None:
        log.error("start-up failed", exc_info=exc)
        message = str(exc)
        if not isinstance(exc, StartupProblem):
            message = f"{type(exc).__name__}: {exc}\n\nThe details are in {self.log_file}"
        self._show("error", message)

    def _show(self, state: str, message: str = "") -> None:
        self._showing = True
        self.window.load_html(page(state, message, icon=self._icon))

    def _may_load(self, url: str) -> bool:
        if self._showing and url.startswith(("data:text/html", "about:blank")):
            self._showing = False
            return True
        if is_own_page(url, self.server.url if self.server else None):
            return True
        parts = urlsplit(url)
        log.warning("refused to load a page from %s://%s", parts.scheme, parts.netloc)
        return False

    def _keep_to_own_pages(self, window) -> None:
        """Never show another site here: it could pass itself off as ZeroKlip, and pywebview gives the bridge to
        whatever page is in the window. New windows, which is also how WebView2 opens a dropped link or file,
        go through open_in_browser instead of pywebview's own handler, which opens anything."""
        if sys.platform != "win32":
            return
        from System import Action

        browser = window.native.browser
        view = browser.webview

        def starting(_, args):
            args.Cancel = not self._may_load(str(args.Uri))

        def new_window(_, args):
            args.Handled = True
            open_in_browser(str(args.Uri))

        def take_new_windows(*_):
            if view.CoreWebView2 is not None:
                view.CoreWebView2.NewWindowRequested -= browser.on_new_window_request
                view.CoreWebView2.NewWindowRequested += new_window

        def attach():
            view.NavigationStarting += starting
            if view.CoreWebView2 is None:  # a window just opened; pywebview's own handler for this runs first
                view.CoreWebView2InitializationCompleted += take_new_windows
            else:
                take_new_windows()

        view.Invoke(Action(attach))

    def _enable_browser_keys(self) -> None:
        """Right-click copy and paste, Ctrl+F and Ctrl+P, which pywebview turns off outside debug mode."""
        if sys.platform != "win32":
            return
        try:
            from System import Action

            view = self.window.native.browser.webview

            def enable():
                view.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
                view.CoreWebView2.Settings.AreBrowserAcceleratorKeysEnabled = True

            view.Invoke(Action(enable))
        except Exception:  # a convenience: never a reason not to start
            log.warning("could not turn on the browser keys", exc_info=True)

    def _close_other_windows(self) -> None:
        import webview

        for window in list(webview.windows):
            if window is not self.window:
                window.destroy()

    # -- called from the pages and the menu ---------------------------------

    def open_app(self) -> None:
        try:
            with self._opening:
                if self.server is None:
                    server = Server(self.settings)
                    server.start()
                    self.server = server
                    log.info("ZeroKlip %s is running on %s", __version__, server.url)
            self.window.load_url(self.server.url)
        except Exception as exc:
            self._failed(exc)

    def reload(self) -> None:
        if self._ready():
            self.window.load_url(self.server.url)

    def open_file(self, path: str) -> None:
        import webview

        if self.server is None or not is_app_file(path):
            log.warning("refused to open %r", path)
            return
        window = webview.create_window(f"{TITLE} document", self.server.url + path, width=960, height=700)
        self._keep_to_own_pages(window)

    def _ready(self) -> bool:
        if self.server is None:
            tell("Finish setting up ZeroKlip first.")
        return self.server is not None

    def _ask_where(self, name: str, kind: str) -> Path | None:
        import webview

        chosen = self.window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name, file_types=(kind,))
        if not chosen:
            return None
        return Path(chosen if isinstance(chosen, str) else chosen[0])

    def save_backup(self) -> None:
        from zeroklip.services import schema

        if not self._ready():
            return
        target = self._ask_where(f"zeroklip-backup-{datetime.now():%Y%m%d-%H%M}.zip", "Backup (*.zip)")
        if target is None:
            return
        try:
            saved = schema.backup(self.settings, target.with_suffix(".zip"))
        except Exception as exc:
            log.exception("backup failed")
            tell(f"The backup failed: {exc}", error=True)
            return
        tell(f"Backup saved to {saved}\n\nKeep a copy on another drive. The encryption key is not in the backup: "
             "save it separately with File > Save a copy of the encryption key.")

    def save_key(self) -> bool:
        if not self.settings.key_file.is_file():
            tell("There is no key file: the key comes from ZEROKLIP_DATA_KEY.", error=True)
            return False
        target = self._ask_where("zeroklip-data.key", "Encryption key (*.key)")
        if target is None:
            return False
        try:
            shutil.copyfile(self.settings.key_file, target)
        except (OSError, shutil.SameFileError) as exc:
            tell(f"The key was not saved: {exc}", error=True)
            return False
        return True

    def open_data_folder(self) -> None:
        if sys.platform == "win32":
            os.startfile(self.settings.data_dir)
        else:
            webbrowser.open(self.settings.data_dir.as_uri())

    def about(self) -> None:
        tell(f"ZeroKlip {__version__}\nOpen-source accounting for South African businesses.\n\n"
             f"Your books are in {self.settings.data_dir}")


def start_logging(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:  # a windowed .exe has no console, and libraries that print would crash
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    handler = RotatingFileHandler(folder / "desktop.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)


def has_webview2() -> bool:
    if sys.platform != "win32":
        return True
    from webview.platforms import winforms

    return winforms.is_chromium


def main() -> int:
    settings = desktop_settings()
    start_logging(settings.data_dir / "logs")
    lock = InstanceLock(settings.data_dir / "desktop.lock")
    if not lock.acquire():
        if not focus_running_window():
            tell("ZeroKlip is already open.")
        return 0
    try:
        if not has_webview2():
            tell("ZeroKlip needs the Microsoft Edge WebView2 Runtime, which this computer does not have. "
                 f"Install it from {WEBVIEW2_URL} and start ZeroKlip again.", error=True)
            return 1
        DesktopApp(settings).run()
        return 0
    except Exception as exc:
        log.exception("ZeroKlip stopped")
        tell(f"ZeroKlip could not start: {exc}\n\nThe details are in {settings.data_dir / 'logs'}", error=True)
        return 1
    finally:
        lock.release()


def leave(code: int) -> None:  # pragma: no cover - ends the process
    """Exit at once. By now the server, the database and the log are closed, but pythonnet would still spend
    about six seconds unloading .NET, and skipping only that step makes .NET crash in its own exit handler."""
    logging.shutdown()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    raise SystemExit(code)


if __name__ == "__main__":  # pragma: no cover
    leave(main())
