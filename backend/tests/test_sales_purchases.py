"""Invoices, credit notes, write-offs, supplier documents, allocations, FX, stock, VAT201."""
from datetime import date
from decimal import Decimal as D

import pytest

from tests.conftest import customer, doc_data, ids, line, pay, post_doc, supplier
from zeroklip.errors import Conflict, Invalid
from zeroklip.models import GLTransaction, Item
from zeroklip.services import allocations, balances, documents, fx, vat
from zeroklip.services.company import get_company, system_account


def gl(db, txn_id):
    return {l.account.code: l.debit - l.credit for l in db.get(GLTransaction, txn_id).lines}


def test_invoice_posting_and_numbering(db, actor):
    accounts, tax, _ = ids(db)
    c = customer(db)
    draft = documents.save(db, actor, "INVOICE", doc_data(
        c, date(2026, 6, 10), [line(price="999.99", qty="3", tax_code_id=tax["S15"], account_id=accounts["4000"])]))
    assert draft.number is None and draft.status == "DRAFT"
    invoice = documents.post(db, actor, draft.id)
    assert invoice.number == "INV00001"
    assert (invoice.subtotal, invoice.tax_total, invoice.total) == (D("2999.97"), D("450.00"), D("3449.97"))
    entries = gl(db, invoice.gl_transaction_id)
    assert entries == {"1100": D("3449.97"), "4000": D("-2999.97"), "2200": D("-450.00")}
    with pytest.raises(Conflict):
        documents.post(db, actor, invoice.id)


def test_tax_inclusive_pricing(db, actor):
    accounts, tax, _ = ids(db)
    invoice = post_doc(db, actor, "INVOICE", customer(db), date(2026, 6, 10),
                       [line(price="1150.00", tax_code_id=tax["S15"], account_id=accounts["4000"])], tax_inclusive=True)
    assert (invoice.subtotal, invoice.tax_total, invoice.total) == (D("1000.00"), D("150.00"), D("1150.00"))


def test_credit_note_needs_reason_and_auto_allocates(db, actor):
    accounts, tax, _ = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    with pytest.raises(Invalid, match="reason"):
        post_doc(db, actor, "CREDIT_NOTE", c, date(2026, 6, 12),
                 [line(price="200", tax_code_id=tax["S15"], account_id=accounts["4000"])], related=invoice.id)
    credit = post_doc(db, actor, "CREDIT_NOTE", c, date(2026, 6, 12),
                      [line(price="200", tax_code_id=tax["S15"], account_id=accounts["4000"])], related=invoice.id,
                      reason="Discount agreed")
    assert credit.number == "CRN00001"
    assert allocations.outstanding(db, invoice) == D("1150.00") - D("230.00")
    assert gl(db, credit.gl_transaction_id) == {"4000": D("200.00"), "2200": D("30.00"), "1100": D("-230.00")}


def test_receipt_allocation_and_unallocated_balance(db, actor):
    accounts, tax, bank = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(tax_code_id=tax["S15"], account_id=accounts["4000"])])
    receipt = pay(db, actor, "RECEIPT", c, date(2026, 6, 20), "2000.00", bank, [(invoice, "1150.00")])
    assert allocations.outstanding(db, invoice) == 0
    assert allocations.outstanding(db, receipt) == D("850.00")
    with pytest.raises(Invalid, match="outstanding"):
        allocations.allocate(db, actor, receipt, invoice, D("1"), date(2026, 6, 21))
    from zeroklip.services import parties

    assert parties.ledger_balance(db, "customer", c.id) == D("-850.00")  # in credit


def test_foreign_currency_realised_gain_and_loss(db, actor):
    accounts, tax, bank = ids(db)
    usd = customer(db, "US1", currency="USD")
    invoice = post_doc(db, actor, "INVOICE", usd, date(2026, 6, 10),
                       [line(qty="10", price="100", tax_code_id=tax["Z0"], account_id=accounts["4010"])], rate=D("18.00"))
    assert invoice.base_total == D("18000.00")
    pay(db, actor, "RECEIPT", usd, date(2026, 6, 20), "600.00", bank, [(invoice, "600.00")], bank_amount="11100.00")
    pay(db, actor, "RECEIPT", usd, date(2026, 6, 25), "400.00", bank, [(invoice, "400.00")], bank_amount="7000.00")
    fx_account = system_account(db, "FX_REALISED").id
    # first part: 600 x (18.50 - 18.00) = +300 gain; second: 7000 - (18000 - 10800) = -200 loss
    assert balances.balance(db, fx_account) == D("-100.00")
    assert balances.balance(db, system_account(db, "AR_CONTROL").id) == 0


def test_supplier_foreign_payment_loss(db, actor):
    accounts, tax, bank = ids(db)
    aws = supplier(db, "AWS", currency="USD")
    bill = post_doc(db, actor, "SUPPLIER_INVOICE", aws, date(2026, 6, 3),
                    [line(price="100", tax_code_id=tax["P15"], account_id=accounts["5010"])], rate=D("18.00"),
                    reference="AWS-1")
    assert bill.base_total == D("2070.00")
    pay(db, actor, "SUPPLIER_PAYMENT", aws, date(2026, 6, 30), "115.00", bank, [(bill, "115.00")], bank_amount="2127.50")
    assert balances.balance(db, system_account(db, "FX_REALISED").id) == D("57.50")  # loss (debit)
    assert balances.balance(db, system_account(db, "AP_CONTROL").id) == 0


def test_unrealised_revaluation_posts_and_reverses(db, actor):
    accounts, tax, _ = ids(db)
    usd = customer(db, "US1", currency="USD")
    post_doc(db, actor, "INVOICE", usd, date(2026, 6, 10),
             [line(qty="1", price="1000", tax_code_id=tax["Z0"], account_id=accounts["4010"])], rate=D("18.00"))
    result = fx.revalue(db, actor, date(2026, 6, 30), {"USD": D("18.40")})
    assert result["total"] == D("400.00")
    unrealised = system_account(db, "FX_UNREALISED").id
    assert balances.balance(db, unrealised, as_at=date(2026, 6, 30)) == D("-400.00")
    assert balances.balance(db, unrealised, as_at=date(2026, 7, 1)) == 0


def test_supplier_invoice_duplicate_reference_refused(db, actor):
    accounts, tax, _ = ids(db)
    s = supplier(db)
    post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 3), [line(tax_code_id=tax["P15"], account_id=accounts["6130"])],
             reference="INV-77")
    with pytest.raises(Conflict, match="already captured"):
        post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 4),
                 [line(tax_code_id=tax["P15"], account_id=accounts["6130"])], reference="INV-77")


def test_non_claimable_vat_goes_to_expense(db, actor):
    accounts, tax, _ = ids(db)
    bill = post_doc(db, actor, "SUPPLIER_INVOICE", supplier(db), date(2026, 6, 3),
                    [line(price="1000", tax_code_id=tax["PNC15"], account_id=accounts["6070"])], reference="REST-1")
    assert gl(db, bill.gl_transaction_id) == {"6070": D("1150.00"), "2000": D("-1150.00")}


def test_bad_debt_write_off_claims_vat_in_field_17(db, actor):
    accounts, tax, _ = ids(db)
    c = customer(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(price="2000", tax_code_id=tax["S15"],
                                                                         account_id=accounts["4000"])])
    write_off = post_doc(db, actor, "WRITE_OFF", c, date(2026, 6, 28), [line(price="2300", tax_code_id=tax["S15"])],
                         tax_inclusive=True, related=invoice.id, reason="Customer liquidated")
    assert allocations.outstanding(db, invoice) == 0
    assert gl(db, write_off.gl_transaction_id) == {"6260": D("2000.00"), "2200": D("300.00"), "1100": D("-2300.00")}
    result = vat.compute(db, date(2026, 5, 1), date(2026, 6, 30))
    assert result["values"]["17"] == D("300.00")
    assert result["values"]["4"] == D("300.00")
    assert result["values"]["20"] == 0


def test_stock_items_move_at_average_cost(db, actor):
    accounts, tax, _ = ids(db)
    item = Item(code="KEY", name="Security key", item_type="STOCK", income_account_id=accounts["4020"],
                sales_tax_code_id=tax["S15"], purchase_tax_code_id=tax["P15"])
    db.add(item)
    db.flush()
    s = supplier(db)
    post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 1), [line(qty="10", price="500", item_id=item.id)],
             reference="A1")
    post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 2), [line(qty="10", price="600", item_id=item.id)],
             reference="A2")
    assert item.quantity_on_hand == D("20") and item.average_cost == D("550")
    invoice = post_doc(db, actor, "INVOICE", customer(db), date(2026, 6, 5), [line(qty="4", price="950", item_id=item.id)])
    entries = gl(db, invoice.gl_transaction_id)
    assert entries["5000"] == D("2200.00") and entries["1200"] == D("-2200.00")
    assert item.quantity_on_hand == D("16")
    with pytest.raises(Invalid, match="in stock"):
        post_doc(db, actor, "INVOICE", customer(db, "C2"), date(2026, 6, 6), [line(qty="17", price="950", item_id=item.id)])


def test_quote_converts_to_invoice(db, actor):
    accounts, tax, _ = ids(db)
    c = customer(db)
    quote = documents.save(db, actor, "QUOTE", doc_data(c, date(2026, 6, 1), [line(tax_code_id=tax["S15"],
                                                                                    account_id=accounts["4000"])]))
    assert quote.number == "QUO00001"
    invoice = documents.convert(db, actor, quote.id)
    assert invoice.doc_type == "INVOICE" and invoice.status == "DRAFT" and quote.status == "CONVERTED"
    with pytest.raises(Conflict):
        documents.convert(db, actor, quote.id)


def test_not_vat_registered_cannot_charge_vat(db, actor):
    accounts, tax, _ = ids(db)
    get_company(db).vat_registered = False
    with pytest.raises(Invalid, match="not registered for VAT"):
        documents.save(db, actor, "INVOICE", doc_data(customer(db), date(2026, 6, 1),
                                                      [line(tax_code_id=tax["S15"], account_id=accounts["4000"])]))


def test_vat201_fields_sars_and_net_modes(db, actor):
    accounts, tax, bank = ids(db)
    c, s = customer(db), supplier(db)
    invoice = post_doc(db, actor, "INVOICE", c, date(2026, 6, 10), [line(price="10000", tax_code_id=tax["S15"],
                                                                         account_id=accounts["4000"])])
    post_doc(db, actor, "INVOICE", customer(db, "X1", currency="USD"), date(2026, 6, 11),
             [line(price="100", tax_code_id=tax["Z0"], account_id=accounts["4010"])], rate=D("18"))
    post_doc(db, actor, "CREDIT_NOTE", c, date(2026, 6, 12), [line(price="1000", tax_code_id=tax["S15"],
                                                                   account_id=accounts["4000"])],
             related=invoice.id, reason="Overcharge")
    post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 5), [line(price="4000", tax_code_id=tax["P15"],
                                                                       account_id=accounts["6140"])], reference="R1")
    post_doc(db, actor, "SUPPLIER_INVOICE", s, date(2026, 6, 6), [line(price="20000", tax_code_id=tax["PC15"],
                                                                       account_id=accounts["1500"])], reference="R2")
    result = vat.compute(db, date(2026, 5, 1), date(2026, 6, 30))
    v = result["values"]
    assert v["1"] == D("11500.00") and v["4"] == D("1500.00")
    assert v["2"] == D("1800.00")
    assert v["14"] == D("3000.00") and v["15"] == D("600.00") and v["18"] == D("150.00")
    assert v["13"] == D("1500.00") and v["19"] == D("3750.00") and v["20"] == D("-2250.00")
    assert result["ledger_net"] == v["20"] and not result["warnings"]
    get_company(db).vat_credit_note_mode = "NET"
    v = vat.compute(db, date(2026, 5, 1), date(2026, 6, 30))["values"]
    assert v["1"] == D("10350.00") and v["4"] == D("1350.00") and v["18"] == 0 and v["20"] == D("-2250.00")


def test_vat_submission_locks_and_transfers(db, actor):
    accounts, tax, bank = ids(db)
    post_doc(db, actor, "INVOICE", customer(db), date(2026, 6, 10),
             [line(price="10000", tax_code_id=tax["S15"], account_id=accounts["4000"])])
    vat_return = vat.prepare(db, actor, date(2026, 5, 1), date(2026, 6, 30))
    assert vat_return.fields["20"] == "1500.00"
    vat.submit(db, actor, vat_return.id, "SARS-REF-1", None)
    assert get_company(db).vat_lock_date == date(2026, 6, 30)
    assert balances.balance(db, system_account(db, "VAT_OUTPUT").id) == 0
    assert balances.balance(db, system_account(db, "VAT_CONTROL").id) == D("-1500.00")
    with pytest.raises(Invalid, match="already been submitted"):
        post_doc(db, actor, "INVOICE", customer(db, "C9"), date(2026, 6, 20),
                 [line(price="10", tax_code_id=tax["S15"], account_id=accounts["4000"])])
    post_doc(db, actor, "INVOICE", customer(db, "C10"), date(2026, 7, 1),
             [line(price="10", tax_code_id=tax["S15"], account_id=accounts["4000"])])
    with pytest.raises(Invalid, match="period containing"):
        vat.prepare(db, actor, date(2026, 7, 1), date(2026, 7, 31))
