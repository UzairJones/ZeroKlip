"""Regression tests for the issues found by the ZeroKlipTests pentest and payroll checks (December 2026)."""
from datetime import date
from decimal import Decimal as D

import pytest

from tests.conftest import customer, doc_data, ids, line, pay, post_doc
from zeroklip.errors import Forbidden, Invalid
from zeroklip.models import Employee
from zeroklip.security.passwords import password_problem
from zeroklip.services import allocations, documents, ledger, payroll, posting, setup
from zeroklip.services.audit import Actor
from zeroklip.services.company import get_company


def test_eti_is_not_claimed_below_the_minimum_wage():
    emp = Employee(eti_eligible=True, date_of_birth=date(2004, 7, 7), start_date=date(2026, 6, 1))
    # R4 000 for 173.33 hours is R23.08 an hour, below the R30.23 national minimum wage (ETI Act s4)
    assert payroll.eti_amount(emp, date(2026, 8, 31), D("4000"), D("173.33")) == 0
    assert payroll.eti_amount(emp, date(2026, 8, 31), D("6000"), D("173.33")) == D("1125.00")


@pytest.mark.parametrize("weak", ["Password1234!", "Welcome@12345", "Qwerty123456!", "P@ssw0rd2026!"])
def test_decorated_common_passwords_are_refused(weak):
    assert password_problem(weak) and "too common" in password_problem(weak)


def test_strong_passphrases_are_still_accepted():
    assert password_problem("Correct-Horse-Battery-9!") is None
    assert password_problem("Fynbos-Ledger-Kloof-2026!") is None


def _second_user(db, actor, role="accountant"):
    user = setup.create_user(db, actor, email=f"{role}2@company.test", full_name="Second Person", role=role,
                             password="Another-Long-Passw0rd!")
    return Actor(user.id, user.email, role, None)


def test_the_last_editor_of_a_draft_cannot_post_it(db, actor):
    accounts, tax, _ = ids(db)
    get_company(db).segregation_of_duties = True
    c = customer(db)
    draft = documents.save(db, actor, "INVOICE", doc_data(c, date(2026, 6, 10), [line(tax_code_id=tax["S15"],
                                                                                    account_id=accounts["4000"])]))
    editor = _second_user(db, actor)
    documents.save(db, editor, "INVOICE", doc_data(c, date(2026, 6, 10), [line(price="9999", tax_code_id=tax["S15"],
                                                                             account_id=accounts["4000"])]), draft.id)
    with pytest.raises(Forbidden):
        documents.post(db, editor, draft.id)
    documents.post(db, actor, draft.id)     # the original capturer may now approve the edited version


def test_journals_to_vat_accounts_respect_the_vat_lock(db, actor):
    accounts, _, _ = ids(db)
    get_company(db).vat_lock_date = date(2026, 6, 30)
    lines = [posting.Line(account_id=accounts["2200"], debit=D("150")),
             posting.Line(account_id=accounts["4000"], credit=D("150"))]
    with pytest.raises(Invalid, match="VAT has already been submitted"):
        posting.post(db, actor, txn_date=date(2026, 6, 15), source_type="journal", source_id=None,
                     description="Quiet VAT adjustment", lines=lines)
    posting.post(db, actor, txn_date=date(2026, 7, 1), source_type="journal", source_id=None,
                 description="VAT adjustment in the next period", lines=lines)


def test_allocations_cannot_be_dated_in_a_locked_period(db, actor):
    from zeroklip.services import periods

    accounts, tax, bank = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    receipt = pay(db, actor, "RECEIPT", c, date(2026, 7, 5), "1150.00", bank)
    periods.set_locked(db, actor, periods.period_for(db, date(2026, 6, 10)).id, True)
    with pytest.raises(Invalid, match="locked"):
        allocations.allocate(db, actor, receipt, invoice, D("1150.00"), date(2026, 6, 30))
    allocations.allocate(db, actor, receipt, invoice, D("1150.00"), date(2026, 7, 5))


def test_changing_the_mail_server_forgets_the_password(api):
    api.put("/company", json={"smtp_host": "mail.company.test", "smtp_port": 587, "smtp_security": "starttls",
                              "smtp_username": "accounts", "smtp_password": "Mailbox-Secret-1",
                              "smtp_from": "accounts@company.test"})
    assert api.get("/company").json()["smtp_password_set"] is True
    assert api.put("/company", json={"smtp_host": "evil.example"}).status_code == 200
    assert api.get("/company").json()["smtp_password_set"] is False
    res = api.put("/company", json={"smtp_security": "none", "smtp_password": "Mailbox-Secret-1"})
    assert res.status_code == 422, "a password would be sent without encryption"


@pytest.mark.parametrize("security", ["ssl", "starttls", "none"])
def test_a_mail_server_that_is_not_there_is_said_plainly(security):
    import socket
    from types import SimpleNamespace

    from zeroklip.services import mailer

    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]      # free again after this
    company = SimpleNamespace(trading_name="Karoo Coffee", legal_name="Karoo Coffee", smtp_from="accounts@company.test", smtp_host="127.0.0.1",
                              smtp_port=port, smtp_security=security, smtp_username=None, smtp_password=None)
    with pytest.raises(Invalid, match="could not be reached"):
        mailer.send(company, "someone@company.test", "Invoice", "Hello", [])


def test_out_of_range_ids_answer_404(api):
    assert api.get("/customers/99999999999999999999999").status_code == 404


def test_upgrade_puts_back_missing_ledger_triggers(env):
    import sqlite3

    from zeroklip.services import schema

    path = env.database_url.split("sqlite:///", 1)[1]
    db = sqlite3.connect(path)
    with db:
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
            db.execute(f'DROP TRIGGER "{name}"')
    db.close()
    schema.ensure_guards(env.database_url)
    db = sqlite3.connect(path)
    count = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger'").fetchone()[0]
    db.close()
    assert count == 8
