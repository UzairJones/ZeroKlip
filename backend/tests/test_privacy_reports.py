"""POPIA tools, attachments, field encryption, demo-data report consistency, migrations."""
from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import inspect, text

from tests.conftest import customer, ids, line, post_doc
from zeroklip.errors import Conflict, Invalid
from zeroklip.models import Supplier
from zeroklip.services import attachments, demo, periods, privacy, reports, vat
from zeroklip.services.company import get_company


def test_sensitive_fields_are_encrypted_at_rest(db, actor):
    supplier = Supplier(code="S9", name="Bank Detail Ltd", bank_account_number="62012345678")
    db.add(supplier)
    db.commit()
    raw = db.execute(text("SELECT bank_account_number FROM suppliers WHERE code = 'S9'")).scalar()
    assert raw and "62012345678" not in raw and raw.startswith("k")
    assert db.get(Supplier, supplier.id).bank_account_number == "62012345678"


def test_export_and_retention_rules(db, actor):
    accounts, tax, _ = ids(db)
    c = customer(db, email="person@example.test")
    post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    data = privacy.export_subject(db, actor, "customer", c.id)
    assert data["personal_information"]["email"] == "person@example.test"
    assert len(data["documents"]) == 1
    with pytest.raises(Invalid, match="10 characters"):
        privacy.anonymise(db, actor, "customer", c.id, "short")
    with pytest.raises(Conflict, match="must be kept until"):
        privacy.anonymise(db, actor, "customer", c.id, "Customer asked for deletion under POPIA s24")


def test_anonymise_after_retention(db, actor):
    c = customer(db, email="old@example.test", phone="0215550000")
    db.flush()
    result = privacy.anonymise(db, actor, "customer", c.id, "No activity ever; removing contact details")
    assert result["anonymised"]
    assert c.name.startswith("Anonymised") and c.email is None and not c.is_active


def test_attachment_type_is_sniffed_and_posted_records_keep_files(db, actor, env):
    accounts, tax, _ = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    pdf = attachments.store(db, actor, "document", invoice.id, "../../evil.pdf", b"%PDF-1.7\n...")
    assert pdf.content_type == "application/pdf" and pdf.filename == "evil.pdf"
    assert attachments.path_of(pdf).parent == env.attachments_dir
    with pytest.raises(Invalid):
        attachments.store(db, actor, "document", invoice.id, "x.exe", b"MZ\x90\x00\x03\x00" + b"\x00" * 100)
    with pytest.raises(Invalid):
        attachments.store(db, actor, "document", invoice.id, "x.zip", b"PK\x03\x04rest")
    with pytest.raises(Conflict, match="must be kept"):
        attachments.delete(db, actor, pdf.id)
    renamed = attachments.store(db, actor, "document", invoice.id, "receipt.txt", b"\x89PNG\r\n\x1a\nrest")
    assert renamed.content_type == "image/png" and renamed.filename.endswith(".png")


def test_demo_books_reconcile_everywhere(db, actor):
    demo.load(db, actor, today=date(2026, 12, 18))
    today = date(2026, 12, 18)
    assert reports.trial_balance(db, today)["meta"]["balanced"]
    assert reports.balance_sheet(db, today, compare=date(2026, 9, 30))["meta"]["balanced"]
    year = periods.year_for(db, today)
    assert reports.cash_flow(db, year.start_date, today)["meta"]["reconciles"]
    assert reports.ageing(db, "customer", today)["meta"]["reconciles"]
    assert reports.ageing(db, "supplier", today)["meta"]["reconciles"]
    assert reports.stock_valuation(db)["meta"]["reconciles"]
    statement = reports.statement(db, "customer", 1, date(2026, 8, 1), today)
    assert statement["meta"]["closing"] == D("0.00")
    for start, end in ((date(2026, 7, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 10, 31))):
        result = vat.compute(db, start, end)
        assert result["ledger_net"] == result["values"]["20"]
    income = reports.income_statement(db, year.start_date, today, date(2025, 3, 1), date(2025, 12, 18))
    assert income["rows"][-1]["kind"] == "total"
    estimate = reports.income_tax_estimate(db, year.id)
    assert estimate["meta"]["tax"] >= 0
    assert get_company(db).trading_name == "Example Software"


def test_migrations_match_the_models(tmp_path, monkeypatch):
    """A fresh database built by Alembic has exactly the tables, columns and triggers of the models."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from zeroklip.db.base import Base
    from zeroklip.services import schema

    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    schema.upgrade(url)
    engine = create_engine(url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        assert diff == [], diff
        triggers = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger'"))}
    assert "trg_gl_lines_no_update" in triggers and "trg_audit_log_no_delete" in triggers
    assert len(inspect(engine).get_table_names()) >= 54
    assert schema.current_revision(engine) == schema.head_revision(url)
    engine.dispose()


def test_backup_and_restore_roundtrip(env, db, actor, tmp_path):
    from zeroklip.db import get_engine
    from zeroklip.services import schema

    customer(db, "KEEP")
    db.commit()
    archive = schema.backup(env, tmp_path / "backups")
    assert archive.exists() and archive.suffix == ".zip"
    customer(db, "LATER")
    db.commit()
    db.close()
    get_engine().dispose()
    schema.restore(env, archive)
    with get_engine().connect() as connection:
        codes = {row[0] for row in connection.execute(text("SELECT code FROM customers"))}
    assert "KEEP" in codes and "LATER" not in codes
