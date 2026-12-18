"""Statement parsing, matching, reconciliation, cashbook, assets, depreciation, wear and tear, loans."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from tests.conftest import customer, ids, line, pay, post_doc
from zeroklip.errors import Conflict, Invalid
from zeroklip.models import AssetCategory, FiscalYear, GLTransaction
from zeroklip.services import assets, balances, banking, cashbook, loans, statements


def test_parse_amount_formats():
    pa = statements.parse_amount
    assert pa("R 1 234,56") == D("1234.56")
    assert pa("1,234.56") == D("1234.56")
    assert pa("(50.00)") == D("-50.00")
    assert pa("50.00 Dr") == D("-50.00")
    assert pa("75.10 Cr") == D("75.10")
    assert pa("-1 000.00") == D("-1000.00")
    assert pa("ZAR 12.5") == D("12.50")
    assert pa("") is None


def test_csv_import_detects_columns_and_dedupes(db, actor):
    _, _, bank = ids(db)
    content = (b"Account: 62012345678\nStatement period: June 2026\n"
               b"Date;Description;Debit;Credit;Balance\n"
               b"01/06/2026;OPENING;;;1000,00\n"
               b"02/06/2026;BANK FEE;45,00;;955,00\n"
               b"02/06/2026;BANK FEE;45,00;;910,00\n"
               b"05/06/2026;CUSTOMER PAYMENT;;1 150,00;2060,00\n")
    first = banking.import_statement(db, actor, bank.id, "june.csv", content, "csv")
    assert first.line_count == 3  # zero rows skipped; identical fees on one day are kept as two lines
    again = banking.import_statement(db, actor, bank.id, "june.csv", content, "csv")
    assert (again.line_count, again.duplicate_count) == (0, 3)


def test_ofx_and_qif_parsing():
    ofx = (b"OFXHEADER:100\n<OFX><BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260603120000<TRNAMT>-385.00"
           b"<FITID>ABC123<NAME>MONTHLY FEE</STMTTRN><STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20260604<TRNAMT>1150.00"
           b"<FITID>ABC124<NAME>ACME</STMTTRN></BANKTRANLIST></OFX>")
    lines = statements.parse_ofx(ofx)
    assert [(l.line_date, l.amount, l.fit_id) for l in lines] == [
        (date(2026, 6, 3), D("-385.00"), "ABC123"), (date(2026, 6, 4), D("1150.00"), "ABC124")]
    qif = b"!Type:Bank\nD03/06/2026\nT-385.00\nPMONTHLY FEE\n^\nD04/06/2026\nT1,150.00\nPACME\n^\n"
    assert [l.amount for l in statements.parse_qif(qif)] == [D("-385.00"), D("1150.00")]


def test_match_book_and_reconcile(db, actor):
    accounts, tax, bank = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 1), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    pay(db, actor, "RECEIPT", c, date(2026, 6, 5), "1150.00", bank, [(invoice, "1150.00")])
    csv = b"Date,Description,Amount\n2026/06/05,ACME PAYMENT,1150.00\n2026/06/30,MONTHLY FEE,-385.00\n"
    banking.import_statement(db, actor, bank.id, "s.csv", csv, "csv")
    assert banking.auto_match(db, actor, bank.id) == {"matched": 1}
    from zeroklip.models import BankRule, StatementLine
    from sqlalchemy import select

    db.add(BankRule(name="Fees", match_text="monthly fee", direction="OUT", account_id=accounts["6020"],
                    tax_code_id=tax["P15"], priority=1))
    db.flush()
    assert banking.apply_rules(db, actor, bank.id) == {"booked": 1}
    assert banking.unmatched_count(db, bank.id) == 0
    rec = banking.start_reconciliation(db, actor, bank.id, date(2026, 6, 30), D("765.00"))
    info = banking.summary(db, rec)
    assert info["difference"] == 0  # both matched lines were ticked automatically
    banking.complete(db, actor, rec.id)
    with pytest.raises(Invalid):
        banking.start_reconciliation(db, actor, bank.id, date(2026, 6, 1), D("0"))
    fee_line = db.execute(select(StatementLine).where(StatementLine.amount == D("-385.00"))).scalar_one()
    with pytest.raises(Conflict, match="completed reconciliation"):
        banking.unmatch(db, actor, fee_line.id)


def test_reconciliation_out_by_amount_cannot_complete(db, actor):
    accounts, tax, bank = ids(db)
    entry = cashbook.save(db, actor, NS(kind="PAYMENT", bank_account_id=bank.id, entry_date=date(2026, 6, 3),
                                        payee="FNB", reference=None, description="Fees",
                                        lines=[NS(account_id=accounts["6020"], description=None, amount=D("115.00"),
                                                  tax_code_id=tax["P15"], cost_centre_id=None)]))
    cashbook.post(db, actor, entry.id)
    rec = banking.start_reconciliation(db, actor, bank.id, date(2026, 6, 30), D("-100.00"))
    with pytest.raises(Invalid, match="out by"):
        banking.complete(db, actor, rec.id)


def test_cashbook_payment_splits_vat(db, actor):
    accounts, tax, bank = ids(db)
    entry = cashbook.save(db, actor, NS(kind="PAYMENT", bank_account_id=bank.id, entry_date=date(2026, 6, 3),
                                        payee="FNB", reference=None, description="Fees",
                                        lines=[NS(account_id=accounts["6020"], description=None, amount=D("115.00"),
                                                  tax_code_id=tax["P15"], cost_centre_id=None)]))
    entry = cashbook.post(db, actor, entry.id)
    lines = {l.account.code: l.debit - l.credit for l in db.get(GLTransaction, entry.gl_transaction_id).lines}
    assert lines == {"1000": D("-115.00"), "6020": D("100.00"), "2210": D("15.00")}
    with pytest.raises(Invalid, match="customer receipt"):
        cashbook.save(db, actor, NS(kind="RECEIPT", bank_account_id=bank.id, entry_date=date(2026, 6, 3), payee=None,
                                    reference=None, description=None,
                                    lines=[NS(account_id=accounts["1100"], description=None, amount=D("1"),
                                              tax_code_id=None, cost_centre_id=None)]))


def test_transfer_between_accounts(db, actor):
    from sqlalchemy import select

    from zeroklip.models import BankAccount

    banks = db.execute(select(BankAccount).order_by(BankAccount.id)).scalars().all()
    cashbook.transfer(db, actor, from_bank_id=banks[0].id, to_bank_id=banks[1].id, amount=D("5000"),
                      on=date(2026, 6, 10), reference=None, description=None)
    assert balances.balance(db, banks[1].account_id) == D("5000.00")
    assert balances.balance(db, banks[0].account_id) == D("-5000.00")


def _asset(db, actor, cost="36000", acquired=date(2026, 6, 16), **kw):
    category = db.query(AssetCategory).filter(AssetCategory.name.like("Computers - laptops%")).one()
    return assets.create_asset(db, actor, NS(
        asset_number=None, name=kw.get("name", "Laptop"), description=None, category_id=category.id,
        serial_number=None, location=None, acquisition_date=acquired, cost=D(cost), residual_value=D("0"),
        method=None, useful_life_months=None, reducing_rate=None, depreciation_start_date=None,
        opening_accumulated=None, tax_write_off_years=None, tax_opening_allowances=None, supplier_document_id=None,
        notes=None))


def test_straight_line_depreciation_with_pro_rata_first_month(db, actor):
    asset = _asset(db, actor)  # R36 000 over 36 months = R1 000 a month
    run = assets.run_depreciation(db, actor, 2026, 7)
    # June: 15 of 30 days = 500; July: 1000
    assert run.total == D("1500.00")
    assert assets.accumulated(db, asset) == D("1500.00")
    with pytest.raises(Conflict, match="Nothing to depreciate"):
        assets.run_depreciation(db, actor, 2026, 7)


def test_disposal_removes_cost_and_accumulated(db, actor):
    from zeroklip.services import posting

    accounts, _, _ = ids(db)
    posting.post(db, actor, txn_date=date(2026, 6, 16), source_type="journal", source_id=None, description="Buy laptop",
                 lines=[posting.Line(accounts["1500"], debit=D("36000")), posting.Line(accounts["1000"], credit=D("36000"))])
    asset = _asset(db, actor)
    assets.run_depreciation(db, actor, 2026, 7)
    assets.dispose(db, actor, asset.id, date(2026, 8, 31), D("20000"), "Sold to staff")
    assert asset.status == "DISPOSED"
    assert assets.accumulated(db, asset) == D("2500.00")
    from zeroklip.services.company import system_account

    assert balances.balance(db, system_account(db, "ASSET_DISPOSAL").id) == D("33500.00")  # book value moved
    category = db.get(AssetCategory, asset.category_id)
    assert balances.balance(db, category.asset_account_id) == 0
    assert balances.balance(db, category.accumulated_account_id) == 0


def test_wear_and_tear_apportioned_and_small_items(db, actor):
    _asset(db, actor, cost="36000", acquired=date(2026, 6, 16))  # 3-year write-off, 9 months in FY2027
    _asset(db, actor, cost="5000", acquired=date(2026, 7, 1), name="Monitor")  # under R7 000: full write-off
    year = db.query(FiscalYear).filter(FiscalYear.name == "FY2027").one()
    schedule = assets.tax_schedule(db, year)
    rows = {r["name"]: r for r in schedule["rows"]}
    assert rows["Laptop"]["allowance"] == D("9000.00")  # 36000 / 3 x 9/12
    assert rows["Monitor"]["allowance"] == D("5000.00") and rows["Monitor"]["small_item"]


def test_loan_schedule_and_transactions(db, actor):
    accounts, _, bank = ids(db)
    rows = loans.schedule(D("300000"), D("11.75"), 36, date(2026, 6, 1))
    assert len(rows) == 36
    assert sum((r["capital"] for r in rows), D(0)) == D("300000.00")
    assert rows[0]["interest"] == D("2937.50")
    loan = loans.create_loan(db, actor, NS(name="Term loan", direction="PAYABLE", lender="FNB", account_id=None,
                                           interest_account_id=None, bank_account_id=bank.id, principal=D("300000"),
                                           interest_rate=D("11.75"), start_date=date(2026, 6, 1), term_months=36,
                                           repayment_amount=None, is_connected_party=False, notes=None))
    loans.record_transaction(db, actor, loan.id, NS(kind="DRAWDOWN", txn_date=date(2026, 6, 1), amount=D("300000"),
                                                    interest_portion=None, bank_account_id=None, reference=None))
    instalment = rows[0]["payment"]
    loans.record_transaction(db, actor, loan.id, NS(kind="REPAYMENT", txn_date=date(2026, 7, 1), amount=instalment,
                                                    interest_portion=rows[0]["interest"], bank_account_id=None,
                                                    reference=None))
    assert loans.balance(db, loan) == rows[0]["closing"]
    assert 0 < loans.current_portion(db, loan, date(2026, 7, 1)) < loans.balance(db, loan)
    with pytest.raises(Invalid, match="more than the balance"):
        loans.record_transaction(db, actor, loan.id, NS(kind="REPAYMENT", txn_date=date(2026, 8, 1),
                                                        amount=D("400000"), interest_portion=D("0"),
                                                        bank_account_id=None, reference=None))
