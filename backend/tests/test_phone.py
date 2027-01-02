"""The Android app's side of the engine (android/app/src/main/python/main.py): set-up, sign-in, and moving books between devices.

It runs here as it does on a phone, except for the encryption, which Android does itself (see cryptography/ next to main.py).
"""
from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

from tests.test_desktop import FORM
from zeroklip import config, desktop
from zeroklip.db import get_engine, session_scope
from zeroklip.models import Company, Supplier
from zeroklip.security import crypto
from zeroklip.services import scheduler, schema, setup
from zeroklip.services.audit import Actor, verify_chain

BACKEND = Path(__file__).resolve().parents[1]
SOURCE = BACKEND.parent / "android" / "app" / "src" / "main" / "python" / "main.py"
NUMBER = "62998877665"


@pytest.fixture
def main(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("zeroklip_phone", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with zipfile.ZipFile(tmp_path / "migrations.zip", "w") as packed:       # as the app's build makes it
        for file in [BACKEND / "alembic.ini", *(BACKEND / "migrations").rglob("*")]:
            if file.is_file() and "__pycache__" not in file.parts:
                packed.write(file, file.relative_to(BACKEND).as_posix())
    monkeypatch.setattr(config, "BACKEND_DIR", config.BACKEND_DIR)          # put back afterwards
    monkeypatch.setattr(module, "__file__", str(tmp_path / "main.py"))
    monkeypatch.setattr(module, "_log", lambda folder: None)
    monkeypatch.setattr(scheduler, "start", lambda: None)
    real = module.settings_for
    monkeypatch.setattr(module, "settings_for", lambda folder: real(folder).with_overrides(bcrypt_rounds=4))
    yield module
    try:
        get_engine().dispose()
    except RuntimeError:
        pass


@pytest.fixture
def phone(main, tmp_path):
    main.start(str(tmp_path / "phone"))
    return main.phone


def ask(phone, method, path, body=None, csrf=""):
    headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf, "Host": "evil.example", "Cookie": "zeroklip_session=made-up"}
    status, answered, data = phone.answer(method, "/api/v1" + path, headers, b"" if body is None else json.dumps(body).encode())
    return status, dict(answered), json.loads(data) if data else None


def sign_in(phone, password=FORM["password"], email=FORM["email"]):
    return ask(phone, "POST", "/auth/login", {"email": email, "password": password})


@pytest.fixture
def books(phone):
    assert phone.setup(dict(FORM)) == {"error": None}
    phone.opened()
    return phone


@pytest.fixture
def elsewhere(tmp_path):
    """A backup and the key of books that were made with the Windows app."""
    def make(company=True):
        settings = desktop.desktop_settings({"ZEROKLIP_DATA_DIR": str(tmp_path / "computer"), "ZEROKLIP_BCRYPT_ROUNDS": "4"})
        desktop.prepare(settings)
        if company:
            assert desktop.create_company(FORM) is None
            with session_scope() as db:
                db.add(Supplier(code="FOON", name="Foon Verskaffer", bank_account_number=NUMBER))
        archive = tmp_path / "backup.zip"
        schema.backup(settings, archive)
        get_engine().dispose()
        return archive, settings.key_file.read_text()
    return make


def test_first_start_then_set_up(main, phone, tmp_path):
    assert phone.state() == {"view": "setup", "message": ""}
    assert "legal name" in phone.setup({**FORM, "company": ""})["error"]
    assert phone.setup(dict(FORM)) == {"error": None}
    assert phone.state()["view"] == "app"
    assert "already" in phone.setup(dict(FORM))["error"]
    main.start(str(tmp_path / "phone"))                 # opened again later
    assert main.phone.state()["view"] == "app"


def test_pages_never_see_the_sign_in(books, tmp_path):
    assert ask(books, "GET", "/auth/me")[0] == 401      # a cookie that a page sends counts for nothing
    status, headers, me = sign_in(books)
    assert status == 200 and "set-cookie" not in headers
    assert ask(books, "GET", "/auth/me")[0] == 200
    jar = tmp_path / "phone" / "session"
    assert jar.read_text() not in json.dumps([headers, me])
    assert ask(books, "POST", "/auth/logout")[0] == 403                 # without the page's own token
    assert ask(books, "POST", "/auth/logout", csrf=me["csrf_token"])[0] in (200, 204)
    assert ask(books, "GET", "/auth/me")[0] == 401 and not jar.exists()


def test_sign_in_survives_a_restart(main, books, tmp_path):
    sign_in(books)
    main.start(str(tmp_path / "phone"))
    assert ask(main.phone, "GET", "/auth/me")[0] == 200


def test_only_an_administrator_takes_books_off_the_phone(phone, tmp_path):
    target = tmp_path / "out.zip"
    assert phone.backup(str(target)) is False and phone.key() == "" or phone.view == "setup"
    phone.setup(dict(FORM))
    assert Path(phone.key()).read_text().strip()        # once, right after the set-up, before anybody signs in
    phone.opened()
    assert phone.key() == "" and phone.backup(str(target)) is False and not target.exists()
    me = sign_in(phone)[2]
    assert phone.key() and phone.backup(str(target)) is True and zipfile.ZipFile(target).testzip() is None
    with session_scope() as db:
        setup.create_user(db, email="clerk@company.test", full_name="Clerk", role="bookkeeper", password="Korhaan-Vlakte-2031!", must_change_password=False, actor=Actor.system("test"))
    ask(phone, "POST", "/auth/logout", csrf=me["csrf_token"])
    assert sign_in(phone, "Korhaan-Vlakte-2031!", "clerk@company.test")[0] == 200
    target.unlink()
    assert phone.key() == "" and phone.backup(str(target)) is False and not target.exists()


def test_books_from_a_computer(phone, elsewhere, tmp_path):
    archive, key = elsewhere()
    assert phone.restore(str(archive), f"  {key}\n") == {"error": None, "warning": None}
    assert phone.state()["view"] == "app" and sign_in(phone)[0] == 200
    with session_scope(write=False) as db:
        assert db.query(Supplier).one().bank_account_number == NUMBER
    assert not (tmp_path / "phone" / "books.new").exists()
    assert "already" in phone.restore(str(archive), key)["error"]


def test_what_is_not_a_backup_changes_nothing(phone, elsewhere, tmp_path, monkeypatch):
    archive, key = elsewhere()

    def other(name, **files):
        with zipfile.ZipFile(tmp_path / name, "w") as packed:
            for file, data in files.items():
                packed.writestr(file.replace("_", "."), data)
        return tmp_path / name

    text = tmp_path / "text.zip"
    text.write_text("no zip")
    with zipfile.ZipFile(archive) as packed:
        damaged = bytearray(packed.read("finance.db"))
    damaged[5000:60000] = b"\x55" * 55000
    for file, secret, said in [
        (archive, "nonsense", "not an encryption key"), (archive, crypto.generate_key_text(), "does not belong"), (text, key, "not a backup"),
        (other("empty.zip", readme_txt="hello"), key, "not a backup"), (other("bad.zip", finance_db=b"no database"), key, "damaged"),
        (other("damaged.zip", finance_db=bytes(damaged)), key, "damaged"),
    ]:
        answer = phone.restore(str(file), secret)
        assert said in answer["error"], (file.name, answer)
        assert phone.state()["view"] == "setup" and not (tmp_path / "phone" / "books.new").exists()
    assert phone.setup(dict(FORM)) == {"error": None}       # and a new company can still be made


def test_a_backup_cannot_put_files_anywhere_else(phone, elsewhere, tmp_path):
    archive, key = elsewhere()
    names = ["../out.txt", "attachments/../out.txt", "attachments/../../out.txt", "/out.txt", "C:/out.txt", "..\\out.txt", "attachments\\..\\out.txt", "attachments/a b<c>.txt"]
    with zipfile.ZipFile(archive, "a") as packed:
        for name in names:
            entry = zipfile.ZipInfo("x")
            entry.filename = name               # exactly as it is, whatever this computer makes of it
            packed.writestr(entry, b"planted")
        packed.writestr("attachments/fine.txt", b"fine")
    assert phone.restore(str(archive), key) == {"error": None, "warning": None}
    written = [file.relative_to(tmp_path).as_posix() for file in tmp_path.rglob("*") if file.is_file() and file.read_bytes() in (b"planted", b"fine")]
    assert len(written) == 1 and written[0].endswith("/fine.txt")


def test_a_backup_of_a_newer_version_or_without_a_company(phone, elsewhere, monkeypatch):
    archive, key = elsewhere(company=False)
    assert "no company" in phone.restore(str(archive), key)["error"]
    monkeypatch.setattr(schema, "current_revision", lambda engine: "9999")
    assert "newer" in phone.restore(str(archive), key)["error"]
    assert phone.state()["view"] == "setup"


def test_books_go_back_to_a_computer(books, tmp_path):
    sign_in(books)
    with session_scope() as db:
        db.add(Supplier(code="FOON", name="Foon Verskaffer", bank_account_number=NUMBER))
    archive = tmp_path / "phone.zip"
    assert books.backup(str(archive))
    key = Path(books.key()).read_text()
    get_engine().dispose()
    settings = desktop.desktop_settings({"ZEROKLIP_DATA_DIR": str(tmp_path / "computer"), "ZEROKLIP_BCRYPT_ROUNDS": "4"})
    settings.data_dir.mkdir(parents=True)
    settings.key_file.write_text(key)
    schema.restore(settings, archive)
    assert desktop.prepare(settings) is True
    with session_scope(write=False) as db:
        assert db.get(Company, 1).legal_name == FORM["company"] and db.query(Supplier).one().bank_account_number == NUMBER
        assert verify_chain(db)["ok"]


def test_a_forgotten_password(books):
    assert "Nobody" in books.forgotten("someone@else.test", "Korhaan-Vlakte-2031!")["error"]
    assert "12 characters" in books.forgotten(FORM["email"], "short")["error"]
    assert sign_in(books)[0] == 200                     # nothing changed yet
    assert books.forgotten(FORM["email"].upper(), "Korhaan-Vlakte-2031!") == {"done": True, "error": None}
    assert ask(books, "GET", "/auth/me")[0] == 401      # signed out everywhere
    assert sign_in(books)[0] == 401
    status, _, me = sign_in(books, "Korhaan-Vlakte-2031!")
    assert status == 200 and not me["must_change_password"]


def test_the_date_of_the_last_backup(books):
    assert books.about() == {"backup": None, "key": None}
    books.saved("backup")
    assert books.about()["backup"] > 1_700_000_000 and books.about()["key"] is None


def test_only_known_questions(main, phone):
    assert json.loads(main.call("state", "[]"))["view"] == "setup"
    for name in ("_keep", "may_export", "start", "answer", "__class__", ""):
        with pytest.raises(ValueError):
            main.call(name, "[]")


def test_a_lost_key_is_said_and_nothing_is_overwritten(main, books, tmp_path):
    get_engine().dispose()
    (tmp_path / "phone" / "books" / "data.key").unlink()
    main.start(str(tmp_path / "phone"))
    assert main.phone.state()["view"] == "error" and "encryption key is missing" in main.phone.state()["message"]
    assert main.phone.answer("GET", "/api/v1/auth/me", {}, b"")[0] == 503
