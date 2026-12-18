"""Money types, the posting engine, periods, journals, the audit chain and append-only guards."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import func, select, text, type_coerce
from sqlalchemy.exc import IntegrityError

from tests.conftest import ids
from zeroklip.db.types import Money
from zeroklip.errors import Conflict, Forbidden, Invalid
from zeroklip.models import AuditLog, GLLine, GLTransaction, JournalEntry, Period
from zeroklip.services import ledger, numbering, periods, posting
from zeroklip.services.audit import Actor, verify_chain
from zeroklip.services.company import get_company


def test_money_type_rejects_floats_and_extra_decimals():
    money_type = Money()
    assert money_type.process_bind_param(D("12.34"), None) == 1234
    assert money_type.process_result_value(1234, None) == D("12.34")
    with pytest.raises(TypeError):
        money_type.process_bind_param(12.34, None)
    with pytest.raises(ValueError):
        money_type.process_bind_param(D("12.345"), None)


def test_sum_arithmetic_needs_type_coerce(db, actor):
    accounts, _, bank = ids(db)
    posting.post(db, actor, txn_date=date(2026, 6, 10), source_type="test", source_id=None, description="t",
                 lines=[posting.Line(accounts["1000"], debit=D("10.50")), posting.Line(accounts["3000"], credit=D("10.50"))])
    only_debits = GLLine.debit > 0
    raw = db.execute(select(func.sum(GLLine.debit) - func.sum(GLLine.credit)).where(only_debits)).scalar()
    coerced = db.execute(select(type_coerce(func.sum(GLLine.debit) - func.sum(GLLine.credit), Money()))
                         .where(only_debits)).scalar()
    assert raw == 1050  # the trap: raw cents
    assert coerced == D("10.50")
    assert db.execute(select(func.sum(GLLine.debit))).scalar() == D("10.50")


def test_unbalanced_transaction_is_refused(db, actor):
    accounts, _, _ = ids(db)
    with pytest.raises(Invalid, match="do not equal"):
        posting.post(db, actor, txn_date=date(2026, 6, 10), source_type="test", source_id=None, description="x",
                     lines=[posting.Line(accounts["1000"], debit=D("100")), posting.Line(accounts["3000"], credit=D("99.99"))])


def test_control_accounts_need_a_party(db, actor):
    accounts, _, _ = ids(db)
    with pytest.raises(Invalid, match="needs a customer"):
        posting.post(db, actor, txn_date=date(2026, 6, 10), source_type="test", source_id=None, description="x",
                     lines=[posting.Line(accounts["1100"], debit=D("5")), posting.Line(accounts["4000"], credit=D("5"))])


def test_no_period_or_locked_period_is_refused(db, actor):
    accounts, _, _ = ids(db)
    lines = [posting.Line(accounts["1000"], debit=D("1")), posting.Line(accounts["3000"], credit=D("1"))]
    with pytest.raises(Invalid, match="no financial period"):
        posting.post(db, actor, txn_date=date(2030, 1, 1), source_type="t", source_id=None, description="x", lines=lines)
    june = periods.period_for(db, date(2026, 6, 15))
    periods.set_locked(db, actor, june.id, True)
    with pytest.raises(Invalid, match="locked"):
        posting.post(db, actor, txn_date=date(2026, 6, 15), source_type="t", source_id=None, description="x", lines=lines)


def test_fiscal_year_has_twelve_periods(db):
    year = periods.year_for(db, date(2026, 6, 1))
    assert year.name == "FY2027"
    assert (year.start_date, year.end_date) == (date(2026, 3, 1), date(2027, 2, 28))
    assert [p.number for p in year.periods] == list(range(1, 13))
    assert year.periods[11].end_date == date(2027, 2, 28)


def test_close_year_creates_next_and_locks(db, actor):
    year = periods.year_for(db, date(2026, 6, 1))
    periods.close_year(db, actor, year.id)
    assert all(p.is_locked for p in year.periods)
    assert periods.year_for(db, date(2027, 6, 1)).name == "FY2028"


def test_append_only_triggers(db, actor):
    accounts, tax, _ = ids(db)
    posting.post(db, actor, txn_date=date(2026, 6, 10), source_type="test", source_id=None, description="x",
                 lines=[posting.Line(accounts["1000"], debit=D("115")), posting.Line(accounts["4700"], credit=D("100")),
                        posting.Line(accounts["2200"], credit=D("15"))],
                 vat=[posting.Vat(tax_code_id=tax["S15"], kind="receipt", base_amount=D("100"), tax_amount=D("15"))])
    db.commit()
    for statement in ("UPDATE gl_lines SET debit = 0", "DELETE FROM gl_transactions", "DELETE FROM audit_log",
                      "UPDATE vat_entries SET tax_amount = 0"):
        with pytest.raises(IntegrityError, match="append-only"):
            db.execute(text(statement))
        db.rollback()


def test_reversal_mirrors_and_cannot_repeat(db, actor):
    accounts, _, _ = ids(db)
    txn = posting.post(db, actor, txn_date=date(2026, 6, 10), source_type="journal", source_id=None, description="x",
                       lines=[posting.Line(accounts["1000"], debit=D("50")), posting.Line(accounts["3000"], credit=D("50"))])
    reversal = posting.reverse(db, actor, txn.id, reversal_date=date(2026, 6, 11))
    assert [(l.debit, l.credit) for l in reversal.lines] == [(D("0.00"), D("50.00")), (D("50.00"), D("0.00"))]
    with pytest.raises(Conflict):
        posting.reverse(db, actor, txn.id, reversal_date=date(2026, 6, 12))


def test_journal_with_vat_code_splits_vat(db, actor):
    accounts, tax, _ = ids(db)
    data = NS(journal_date=date(2026, 6, 5), reference="J1", description="Sundry sale paid in cash",
              is_opening_balance=False, lines=[
                  NS(account_id=accounts["1050"], debit=D("115.00"), credit=None, tax_code_id=None, cost_centre_id=None, description=None),
                  NS(account_id=accounts["4700"], debit=None, credit=D("115.00"), tax_code_id=tax["S15"], cost_centre_id=None, description=None)])
    journal = ledger.save_journal(db, actor, data)
    ledger.post_journal(db, actor, journal.id)
    txn = db.get(GLTransaction, journal.gl_transaction_id)
    amounts = {l.account.code: (l.debit, l.credit) for l in txn.lines}
    assert amounts["4700"] == (D("0.00"), D("100.00"))
    assert amounts["2200"] == (D("0.00"), D("15.00"))
    assert journal.number == "JNL00001"


def test_journals_cannot_touch_control_accounts(db, actor):
    accounts, _, _ = ids(db)
    data = NS(journal_date=date(2026, 6, 5), reference=None, description="Bad", is_opening_balance=False, lines=[
        NS(account_id=accounts["1100"], debit=D("1"), credit=None, tax_code_id=None, cost_centre_id=None, description=None),
        NS(account_id=accounts["4000"], debit=None, credit=D("1"), tax_code_id=None, cost_centre_id=None, description=None)])
    with pytest.raises(Invalid, match="control account"):
        ledger.save_journal(db, actor, data)


def test_segregation_of_duties_blocks_self_posting(db, actor):
    accounts, _, _ = ids(db)
    get_company(db).segregation_of_duties = True
    data = NS(journal_date=date(2026, 6, 5), reference=None, description="Accrual", is_opening_balance=False, lines=[
        NS(account_id=accounts["6000"], debit=D("10"), credit=None, tax_code_id=None, cost_centre_id=None, description=None),
        NS(account_id=accounts["2050"], debit=None, credit=D("10"), tax_code_id=None, cost_centre_id=None, description=None)])
    journal = ledger.save_journal(db, actor, data)
    with pytest.raises(Forbidden, match="another user"):
        ledger.post_journal(db, actor, journal.id)
    from zeroklip.services import setup

    second = setup.create_user(db, actor, email="second@company.test", full_name="Second Accountant",
                               role="accountant", password="Another-Long-Passw0rd!")
    other = Actor(second.id, second.email, "accountant", None)
    ledger.post_journal(db, other, journal.id)
    assert db.get(JournalEntry, journal.id).status == "POSTED"


def test_numbering_is_gapless_when_posting_fails(db, actor):
    first = numbering.next_number(db, "INVOICE")
    db.rollback()  # the failed posting's transaction rolls back
    again = numbering.next_number(db, "INVOICE")
    assert first == again == "INV00001"
    assert numbering.next_number(db, "INVOICE") == "INV00002"


def test_audit_chain_detects_tampering(db, actor, env):
    from zeroklip.db import guards

    for n in range(3):
        from zeroklip.services.audit import record

        record(db, actor, "test", "thing", n, f"entry {n}")
    db.commit()
    assert verify_chain(db)["ok"]
    guards.remove(db.connection())
    db.execute(text("UPDATE audit_log SET summary = 'changed' WHERE id = 3"))
    db.commit()
    result = verify_chain(db)
    assert not result["ok"] and result["broken_at"] == 3
    assert db.execute(select(func.count()).select_from(AuditLog)).scalar() >= 3


def test_period_lock_through(db, actor):
    count = periods.lock_through(db, actor, date(2026, 5, 31))
    assert count == 3
    assert db.execute(select(Period).where(Period.start_date == date(2026, 5, 1))).scalar_one().is_locked
