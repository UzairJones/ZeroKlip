"""Test fixtures: every test gets a fresh SQLite database in a temp folder."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from zeroklip.config import load_settings
from zeroklip.db import get_engine, new_session, session_scope
from zeroklip.db import guards
from zeroklip.main import configure_runtime, create_app
from zeroklip.models import Account, BankAccount, Base, Customer, Supplier, TaxCode
from zeroklip.services import documents, payments, setup
from zeroklip.services.audit import Actor

ADMIN_EMAIL = "owner@company.test"
ADMIN_PASSWORD = "Correct-Horse-Battery-9!"
D = Decimal


@pytest.fixture
def env(tmp_path):
    settings = load_settings({
        "ZEROKLIP_DATA_DIR": str(tmp_path), "ZEROKLIP_BCRYPT_ROUNDS": "4", "ZEROKLIP_COOKIE_SECURE": "false",
        "ZEROKLIP_SCHEDULER": "false", "ZEROKLIP_LOGIN_ATTEMPTS_PER_MINUTE": "1000", "ZEROKLIP_MAX_REQUEST_MB": "2",
        "ZEROKLIP_MAX_UPLOAD_MB": "1",
    })
    configure_runtime(settings, create_key=True)
    engine = get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        guards.install(connection)
    with session_scope() as db:
        setup.initialize(db, company={"legal_name": "Example Test (Pty) Ltd", "vat_number": "4123456789"},
                         admin_email=ADMIN_EMAIL, admin_name="Owner Person", admin_password=ADMIN_PASSWORD,
                         start_date=date(2026, 6, 1))
    yield settings
    engine.dispose()


@pytest.fixture
def db(env):
    session = new_session(write=True)
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def actor():
    return Actor(1, ADMIN_EMAIL, "admin", "127.0.0.1")


class Api:
    """TestClient wrapper that sends the CSRF header."""

    def __init__(self, client: TestClient, csrf: str):
        self.client = client
        self.csrf = csrf

    def get(self, path, **kw):
        return self.client.get("/api/v1" + path, **kw)

    def _send(self, method, path, **kw):
        headers = {"X-CSRF-Token": self.csrf, **kw.pop("headers", {})}
        return self.client.request(method, "/api/v1" + path, headers=headers, **kw)

    def post(self, path, **kw):
        return self._send("POST", path, **kw)

    def put(self, path, **kw):
        return self._send("PUT", path, **kw)

    def patch(self, path, **kw):
        return self._send("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self._send("DELETE", path, **kw)


def login(client: TestClient, email: str, password: str) -> Api:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return Api(client, response.json()["csrf_token"])


@pytest.fixture
def app(env):
    from zeroklip.api.routes import auth as auth_routes

    auth_routes._limiter = None
    return create_app(env, start_scheduler=False)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=True) as test_client:
        yield test_client


@pytest.fixture
def api(client):
    return login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


# ---------------------------------------------------------------- data helpers


def ids(db):
    accounts = {a.code: a.id for a in db.execute(select(Account)).scalars()}
    tax = {t.code: t.id for t in db.execute(select(TaxCode)).scalars()}
    bank = db.execute(select(BankAccount).order_by(BankAccount.id)).scalars().first()
    return accounts, tax, bank


def customer(db, code="C1", currency="ZAR", **kw):
    row = Customer(code=code, name=kw.pop("name", f"Customer {code}"), currency_code=currency, **kw)
    db.add(row)
    db.flush()
    return row


def supplier(db, code="S1", currency="ZAR", **kw):
    row = Supplier(code=code, name=kw.pop("name", f"Supplier {code}"), currency_code=currency,
                   vat_number=kw.pop("vat_number", "4111111111"), **kw)
    db.add(row)
    db.flush()
    return row


def line(description="Service", qty="1", price="1000.00", tax_code_id=None, account_id=None, item_id=None):
    return NS(item_id=item_id, description=description, quantity=D(qty), unit_price=D(price), discount_percent=D(0),
              tax_code_id=tax_code_id, account_id=account_id, cost_centre_id=None)


def doc_data(party, when, lines, **kw):
    return NS(party_id=party.id, doc_date=when, due_date=kw.get("due_date"), reference=kw.get("reference"),
              exchange_rate=kw.get("rate"), tax_inclusive=kw.get("tax_inclusive", False), notes=None, terms=None,
              reason=kw.get("reason"), valid_tax_invoice=kw.get("valid_tax_invoice", True),
              is_opening_balance=kw.get("opening", False), related_document_id=kw.get("related"), lines=lines)


def post_doc(db, actor, doc_type, party, when, lines, **kw):
    doc = documents.save(db, actor, doc_type, doc_data(party, when, lines, **kw))
    return documents.post(db, actor, doc.id)


def pay(db, actor, kind, party, when, amount, bank, allocations=(), bank_amount=None):
    data = NS(party_id=party.id, bank_account_id=bank.id, pay_date=when, amount=D(amount),
              bank_amount=D(bank_amount) if bank_amount else None, reference="EFT", method="EFT", notes=None,
              allocations=[NS(type="document", id=d.id, amount=D(a)) for d, a in allocations])
    payment = payments.save(db, actor, kind, data)
    return payments.post(db, actor, payment.id)
