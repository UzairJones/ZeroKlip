"""The desktop app: where data goes, first-run set-up, start-up safety and the loopback server.

The window itself (pywebview) is not needed here; desktop.py only imports it when it opens one.
"""
from __future__ import annotations

import socket
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from zeroklip import config, desktop
from zeroklip.db import get_engine, session_scope
from zeroklip.models import Company, User
from zeroklip.services import schema

FORM = {"company": "Desk Trading (Pty) Ltd", "year_end_month": "2", "vat_registered": True,
        "vat_number": "4123456789", "vat_category": "B", "name": "Owner Person", "email": "owner@company.test",
        "password": "Correct-Horse-Battery-9!", "repeat": "Correct-Horse-Battery-9!"}


@pytest.fixture
def settings(tmp_path):
    yield desktop.desktop_settings({"ZEROKLIP_DATA_DIR": str(tmp_path / "data"), "ZEROKLIP_BCRYPT_ROUNDS": "4",
                                    "ZEROKLIP_SCHEDULER": "false", "ZEROKLIP_COOKIE_SECURE": "true",
                                    "ZEROKLIP_HOST": "0.0.0.0"})
    try:
        get_engine().dispose()
    except RuntimeError:
        pass


def test_settings_stay_on_this_computer(settings, tmp_path):
    assert settings.host == "127.0.0.1"      # even if the environment asks for every interface
    assert settings.cookie_secure is False   # plain http that never leaves the computer
    assert settings.data_dir == (tmp_path / "data").resolve()


def test_data_goes_to_the_user_profile(monkeypatch, tmp_path):
    monkeypatch.setattr(config.sys, "platform", "win32")
    assert desktop.desktop_settings({"LOCALAPPDATA": str(tmp_path)}).data_dir == (tmp_path / "ZeroKlip").resolve()
    assert config.load_settings({}).data_dir == config.BACKEND_DIR / "data"  # the server version is unchanged
    monkeypatch.setattr(config, "FROZEN", True)  # zeroklip-cli.exe must find the same books as ZeroKlip.exe
    assert config.load_settings({"LOCALAPPDATA": str(tmp_path)}).data_dir == (tmp_path / "ZeroKlip").resolve()


def test_first_run_then_set_up(settings):
    assert desktop.prepare(settings) is False
    assert settings.key_file.exists()
    assert desktop.create_company(FORM) is None
    with session_scope(write=False) as db:
        company = db.get(Company, 1)
        assert (company.legal_name, company.vat_number) == ("Desk Trading (Pty) Ltd", "4123456789")
        assert db.query(User).one().must_change_password is False
    key = settings.key_file.read_text()
    assert desktop.prepare(settings) is True  # the second start goes straight to the sign-in
    assert settings.key_file.read_text() == key
    assert desktop.create_company(FORM) == "This database already has a company"


def test_set_up_refuses_bad_answers_and_saves_nothing(settings):
    desktop.prepare(settings)
    for change, message in [
        ({"company": " "}, "legal name"),
        ({"name": ""}, "your name"),
        ({"email": "nobody"}, "email"),
        ({"email": ""}, "email"),
        ({"vat_number": "123"}, "VAT number"),
        ({"vat_category": "Z"}, "VAT category"),
        ({"year_end_month": "13"}, "year-end"),
        ({"year_end_month": None}, "year-end"),
        ({"repeat": "something else"}, "do not match"),
        ({"password": "Welcome@12345", "repeat": "Welcome@12345"}, "too common"),
    ]:
        assert message in (desktop.create_company({**FORM, **change}) or "accepted"), change
        with session_scope(write=False) as db:
            assert db.get(Company, 1) is None and db.query(User).count() == 0


def test_no_vat_number_is_kept_when_not_registered(settings):
    desktop.prepare(settings)
    assert desktop.create_company({**FORM, "vat_registered": False, "vat_number": "junk"}) is None
    with session_scope(write=False) as db:
        company = db.get(Company, 1)
        assert company.vat_registered is False and company.vat_number is None


def test_a_missing_key_is_never_replaced(settings):
    desktop.prepare(settings)
    settings.key_file.unlink()
    with pytest.raises(desktop.StartupProblem, match="encryption key is missing"):
        desktop.prepare(settings)
    assert not settings.key_file.exists()


def test_backs_up_before_an_upgrade_only(settings, monkeypatch):
    desktop.prepare(settings)
    desktop.create_company(FORM)
    desktop.prepare(settings)
    assert not (settings.data_dir / "backups").exists()
    monkeypatch.setattr(schema, "head_revision", lambda url: "a newer one")
    desktop.prepare(settings)
    [backup] = (settings.data_dir / "backups").iterdir()
    with zipfile.ZipFile(backup) as archive:
        copy = Path(archive.extract("finance.db", settings.data_dir / "check"))
    connection = sqlite3.connect(copy)
    assert connection.execute("select legal_name from company").fetchone() == ("Desk Trading (Pty) Ltd",)
    connection.close()


def test_listens_on_loopback_and_moves_off_a_taken_port():
    first = desktop.listen(0)
    port = first.getsockname()[1]
    second = desktop.listen(port)
    try:
        assert first.getsockname()[0] == second.getsockname()[0] == "127.0.0.1"
        assert second.getsockname()[1] != port
    finally:
        first.close()
        second.close()


def test_server_signs_in_over_http_and_only_answers_to_its_own_name(settings):
    desktop.prepare(settings)
    desktop.create_company(FORM)
    server = desktop.Server(settings)
    server.start()
    try:
        with httpx.Client(base_url=server.url) as client:
            assert "ZeroKlip" in client.get("/").text
            assert client.get("/", headers={"Host": "attacker.example"}).status_code == 400
            reply = client.post("/api/v1/auth/login", json={"email": FORM["email"], "password": FORM["password"]})
            assert reply.status_code == 200
            assert "secure" not in reply.headers["set-cookie"].lower()
            assert "strict-transport-security" not in reply.headers
            assert client.get("/api/v1/auth/me").json()["company_name"] == FORM["company"]
        assert (settings.data_dir / "finance.db-wal").exists()
    finally:
        server.stop()
    assert not (settings.data_dir / "finance.db-wal").exists()  # finance.db alone is complete
    with pytest.raises(OSError), socket.create_connection((desktop.HOST, int(server.url.rsplit(":", 1)[1])), 1):
        pass


def test_only_one_instance_per_data_folder(tmp_path):
    first, second = desktop.InstanceLock(tmp_path / "x.lock"), desktop.InstanceLock(tmp_path / "x.lock")
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


@pytest.mark.parametrize("path, allowed", [
    ("/api/v1/sales/documents/1/pdf", True),
    ("/api/v1/customers/1/statement?date_from=2026-06-01&format=pdf", True),
    ("https://attacker.example/", False),
    ("//attacker.example/api/v1/", False),
    ("@attacker.example/api/v1/", False),
    ("/api/v1/../../x", False),
    ("/api/v1/\\\\attacker", False),
    ("/", False),
    (None, False),
])
def test_only_the_apps_own_files_open_in_a_window(path, allowed):
    assert desktop.is_app_file(path) is allowed


@pytest.mark.parametrize("url, allowed", [
    ("http://127.0.0.1:47615", True),
    ("http://127.0.0.1:47615/reports?a=1", True),
    ("http://127.0.0.1:47999/", False),            # another program's page on this computer
    ("http://127.0.0.1:476150/", False),
    ("http://127.0.0.1:47615@attacker.example/", False),
    ("http://127.0.0.1:47615.attacker.example/", False),
    ("https://attacker.example/", False),
    ("file:///C:/page.html", False),
    ("data:text/html,x", False),
    ("about:blank", False),
])
def test_only_the_apps_own_pages_load_in_its_windows(settings, url, allowed):
    app = desktop.DesktopApp(settings)
    assert app._may_load(url) is False  # nothing is served yet
    app.server = SimpleNamespace(url="http://127.0.0.1:47615")
    assert app._may_load(url) is allowed


def test_the_set_up_page_is_let_in_once(settings):
    app = desktop.DesktopApp(settings)
    app.window = SimpleNamespace(load_html=lambda html: None)
    app._show("setup")
    assert app._may_load("https://attacker.example/") is False
    assert app._may_load("data:text/html;charset=utf-8;base64,eA==") is True
    assert app._may_load("data:text/html;charset=utf-8;base64,eA==") is False


def test_only_web_links_leave_for_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(desktop.webbrowser, "open", opened.append)
    for url in ("https://www.sars.gov.za/", "http://example.org/", "file:///C:/setup.exe", "ms-settings:about",
                "about:blank#blocked", "C:\\setup.exe", ""):
        desktop.open_in_browser(url)
    assert opened == ["https://www.sars.gov.za/", "http://example.org/"]


def test_database_errors_do_not_repeat_personal_details(settings):
    desktop.prepare(settings)
    with pytest.raises(IntegrityError) as caught, session_scope() as db:
        db.add(User(email="secret.person@company.test", full_name="Secret Person", password_hash="HASHVALUE"))
        db.flush()
        db.add(User(email="secret.person@company.test", full_name="Secret Person", password_hash="HASHVALUE"))
    assert not [word for word in ("secret.person", "Secret Person", "HASHVALUE") if word in str(caught.value)]


def test_page_escapes_messages(settings):
    html = desktop.page("error", "<script>alert(1)</script>", settings.frontend_dist / "favicon.svg")
    assert "<script>alert(1)" not in html and "&lt;script&gt;alert(1)" in html
    assert 'data-state="error"' in html and "<svg" in html and "{{" not in html
