"""Demo data: a few months of a fictional South African software company's books, for training and testing.

Every figure goes through the normal services (documents, payments, payroll...),
so the demo also exercises the posting rules end to end. Only for an empty database.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict
from zeroklip.money import money
from zeroklip.models import (
    Account,
    AssetCategory,
    BankAccount,
    Budget,
    BudgetLine,
    Customer,
    ExchangeRate,
    GLTransaction,
    Item,
    PayItem,
    Supplier,
    TaxCode,
)
from zeroklip.services import (
    assets,
    banking,
    cashbook,
    documents,
    ledger,
    loans,
    payments,
    payroll,
    periods,
    recurring,
)
from zeroklip.services.audit import Actor
from zeroklip.services.company import get_company

D = Decimal


def load(db: Session, actor: Actor, today: date | None = None) -> dict:
    if db.execute(select(GLTransaction.id).limit(1)).first():
        raise Conflict("The demo can only be loaded into an empty company")
    today = today or date.today()
    company = get_company(db)
    company.trading_name = company.trading_name or "Example Software"
    company.physical_address = company.physical_address or "Unit 1, 1 Example Street\nCape Town City Centre"
    company.city = company.city or "Cape Town"
    company.province = company.province or "Western Cape"
    company.postal_code = company.postal_code or "8001"
    company.vat_number = company.vat_number or "4123456789"
    company.registration_number = company.registration_number or "2021/123456/07"
    company.phone = company.phone or "+27 21 555 0100"
    company.email = company.email or "accounts@company.example"
    company.sdl_liable = True
    company.invoice_terms = "Payment within 30 days of the invoice date. Please use the invoice number as reference."

    start = date(today.year, today.month, 1) - timedelta(days=95)
    start = start.replace(day=1)
    year = periods.ensure_year_for(db, start)
    periods.ensure_year_for(db, today)
    acc = {a.code: a.id for a in db.execute(select(Account)).scalars()}
    tax = {t.code: t.id for t in db.execute(select(TaxCode)).scalars()}
    bank = db.execute(select(BankAccount).where(BankAccount.account_id == acc["1000"])).scalar_one()
    bank.bank_name, bank.branch_code, bank.account_number = "FNB", "250655", "62012345678"

    def day(offset: int) -> date:
        return start + timedelta(days=offset)

    # Opening balances
    journal = ledger.save_journal(db, actor, NS(journal_date=day(0), reference="OPENING", is_opening_balance=True,
                                               description="Opening balances (take-on)", lines=[
        NS(account_id=acc["1000"], debit=D("185000.00"), credit=None, tax_code_id=None, cost_centre_id=None, description=None),
        NS(account_id=acc["3000"], debit=None, credit=D("1000.00"), tax_code_id=None, cost_centre_id=None, description=None),
        NS(account_id=acc["3100"], debit=None, credit=D("184000.00"), tax_code_id=None, cost_centre_id=None, description=None),
    ]))
    ledger.post_journal(db, actor, journal.id)

    customers = {}
    for code, name, currency, vat_no, country in (
        ("ACME", "Acme Retail (Pty) Ltd", "ZAR", "4987654321", "South Africa"),
        ("TMA", "Table Mountain Analytics", "ZAR", None, "South Africa"),
        ("ATL", "Atlantic Logistics CC", "ZAR", "4555123456", "South Africa"),
        ("GLOBEX", "Globex Inc", "USD", None, "United States"),
    ):
        customer = Customer(code=code, name=name, currency_code=currency, vat_number=vat_no, country=country,
                            city="Cape Town" if country == "South Africa" else "Seattle",
                            address="1 Example Road" if country == "South Africa" else "100 Pike Street",
                            email=f"accounts@{code.lower()}.example", payment_terms_days=30,
                            default_tax_code_id=tax["Z0"] if currency == "USD" else tax["S15"])
        db.add(customer)
        customers[code] = customer
    suppliers = {}
    for code, name, currency, vat_no, account in (
        ("CLOUD", "Example Cloud Hosting Ltd", "USD", "4100000001", "5010"),
        ("MOBILE", "Example Mobile (Pty) Ltd", "ZAR", "4100000002", "6090"),
        ("MUNI", "Example Municipality", "ZAR", "4100000003", "6230"),
        ("PROP", "Example Properties", "ZAR", "4100000004", "6140"),
        ("TECH", "Example Tech Supplies", "ZAR", "4100000005", "1500"),
    ):
        supplier = Supplier(code=code, name=name, currency_code=currency, vat_number=vat_no, city="Cape Town",
                            default_account_id=acc[account], payment_terms_days=30)
        db.add(supplier)
        suppliers[code] = supplier
    db.flush()
    db.add(ExchangeRate(currency_code="USD", rate_date=day(0), rate=D("18.250000"), source="demo"))
    db.add(ExchangeRate(currency_code="USD", rate_date=day(40), rate=D("18.600000"), source="demo"))
    items = {
        "SUB": Item(code="SUB", name="Software subscription (monthly)", item_type="SERVICE", unit="month",
                       sales_price=D("4500"), income_account_id=acc["4000"], sales_tax_code_id=tax["S15"]),
        "CONSULT": Item(code="CONSULT", name="Consulting", item_type="SERVICE", unit="hour",
                           sales_price=D("1350"), income_account_id=acc["4010"], sales_tax_code_id=tax["S15"]),
        "PROJECT": Item(code="PROJECT", name="Fixed-price project", item_type="SERVICE", unit="each",
                           sales_price=D("45000"), income_account_id=acc["4010"], sales_tax_code_id=tax["S15"]),
        "HW-KEY": Item(code="HW-KEY", name="Hardware security key", item_type="STOCK", unit="each",
                       sales_price=D("950"), purchase_price=D("520"), income_account_id=acc["4020"],
                       sales_tax_code_id=tax["S15"], purchase_tax_code_id=tax["P15"]),
    }
    for item in items.values():
        db.add(item)
    db.flush()

    def line(description, qty, price, tax_code, account=None, item=None):
        return NS(item_id=items[item].id if item else None, description=description, quantity=D(qty),
                  unit_price=D(price), discount_percent=D(0), tax_code_id=tax[tax_code],
                  account_id=acc[account] if account else None, cost_centre_id=None)

    def doc(doc_type, party, when, lines, reference=None, rate=None, reason=None, related=None, post=True):
        data = NS(party_id=party.id, doc_date=when, due_date=None, reference=reference, exchange_rate=rate,
                  tax_inclusive=False, notes=None, terms=None, reason=reason, valid_tax_invoice=True,
                  is_opening_balance=False, related_document_id=related, lines=lines)
        document = documents.save(db, actor, doc_type, data)
        return documents.post(db, actor, document.id) if post else document

    def pay(kind, party, when, amount, allocations, bank_amount=None, reference="EFT"):
        data = NS(party_id=party.id, bank_account_id=bank.id, pay_date=when, amount=D(amount),
                  bank_amount=D(bank_amount) if bank_amount else None, reference=reference, method="EFT", notes=None,
                  allocations=[NS(type="document", id=d.id, amount=D(a)) for d, a in allocations])
        payment = payments.save(db, actor, kind, data)
        return payments.post(db, actor, payment.id)

    # Stock purchase, supplier invoices
    doc("SUPPLIER_INVOICE", suppliers["TECH"], day(3), [line("Hardware security keys", "20", "520", "P15", item="HW-KEY")],
        reference="CTS-1001")
    laptop_invoice = doc("SUPPLIER_INVOICE", suppliers["TECH"], day(5),
                         [line("MacBook Pro 14 (developer laptop)", "1", "38000", "PC15", account="1500")],
                         reference="CTS-1002")
    aws1 = doc("SUPPLIER_INVOICE", suppliers["CLOUD"], day(4), [line("Cloud hosting", "1", "1450", "P15", account="5010")],
               reference="EUINZA25-0001", rate=D("18.25"))
    rent = doc("SUPPLIER_INVOICE", suppliers["PROP"], day(1), [line("Office rent", "1", "18500", "P15", account="6140")],
               reference="BSP-0901")
    voda = doc("SUPPLIER_INVOICE", suppliers["MOBILE"], day(8), [line("Fibre and mobile", "1", "2390", "P15", account="6090")],
               reference="VC-88812")
    doc("SUPPLIER_INVOICE", suppliers["MUNI"], day(12), [line("Electricity and water", "1", "3120", "P15", account="6230"),
                                                         line("Property rates", "1", "1450", "PZ0", account="6240")],
        reference="MUNI-77123")
    pay("SUPPLIER_PAYMENT", suppliers["PROP"], day(2), "21275.00", [(rent, "21275.00")])
    pay("SUPPLIER_PAYMENT", suppliers["MOBILE"], day(20), "2748.50", [(voda, "2748.50")])
    pay("SUPPLIER_PAYMENT", suppliers["CLOUD"], day(30), "1667.50", [(aws1, "1667.50")], bank_amount="30842.40")

    # Sales
    inv1 = doc("INVOICE", customers["ACME"], day(6), [line("Software subscription", "1", "4500", "S15", item="SUB"),
                                                      line("Onboarding consulting", "6", "1350", "S15", item="CONSULT")],
               reference="PO-4471")
    inv2 = doc("INVOICE", customers["TMA"], day(10), [line("Website project", "1", "45000", "S15", item="PROJECT")])
    inv3 = doc("INVOICE", customers["ATL"], day(14), [line("Hardware security keys", "5", "950", "S15", item="HW-KEY"),
                                                      line("Software subscription", "1", "4500", "S15", item="SUB")])
    usd = doc("INVOICE", customers["GLOBEX"], day(15), [line("Cloud security assessment (exported service)", "20", "150",
                                                             "Z0", account="4010")], rate=D("18.25"))
    pay("RECEIPT", customers["ACME"], day(28), "14490.00", [(inv1, "14490.00")])
    pay("RECEIPT", customers["TMA"], day(41), "30000.00", [(inv2, "30000.00")])
    pay("RECEIPT", customers["GLOBEX"], day(45), "3000.00", [(usd, "3000.00")], bank_amount="55800.00", reference="SWIFT")
    doc("CREDIT_NOTE", customers["ATL"], day(18), [line("Return of one security key", "1", "950", "S15", item="HW-KEY")],
        reason="One key returned unused", related=inv3.id)

    # Cashbook: bank charges and interest
    for when, kind, account, code, amount, description in (
        (day(31), "PAYMENT", "6020", "P15", "385.00", "Monthly bank fees"),
        (day(31), "RECEIPT", "4500", "E", "612.40", "Interest on call account"),
        (day(61), "PAYMENT", "6020", "P15", "385.00", "Monthly bank fees"),
    ):
        entry = cashbook.save(db, actor, NS(kind=kind, bank_account_id=bank.id, entry_date=when, payee="FNB",
                                            reference=None, description=description,
                                            lines=[NS(account_id=acc[account], description=description, amount=D(amount),
                                                      tax_code_id=tax[code], cost_centre_id=None)]))
        cashbook.post(db, actor, entry.id)

    # Fixed asset from the laptop purchase, then depreciation
    category = db.execute(select(AssetCategory).where(AssetCategory.name.like("Computers - laptops%"))).scalar_one()
    assets.create_asset(db, actor, NS(asset_number=None, name="MacBook Pro 14 - developer laptop", description=None,
                                      category_id=category.id, serial_number="C02XY1234", location="Cape Town office",
                                      acquisition_date=day(5), cost=D("38000.00"), residual_value=D("0"), method=None,
                                      useful_life_months=None, reducing_rate=None, depreciation_start_date=None,
                                      opening_accumulated=None, tax_write_off_years=None, tax_opening_allowances=None,
                                      supplier_document_id=laptop_invoice.id, notes=None))
    last_month_end = date(today.year, today.month, 1) - timedelta(days=1)
    assets.run_depreciation(db, actor, last_month_end.year, last_month_end.month)

    # A bank loan
    loan = loans.create_loan(db, actor, NS(name="FNB business term loan", direction="PAYABLE", lender="FNB",
                                           account_id=acc["2600"], interest_account_id=None, bank_account_id=bank.id,
                                           principal=D("300000"), interest_rate=D("11.75"), start_date=day(9),
                                           term_months=36, repayment_amount=None, is_connected_party=False, notes=None))
    loans.record_transaction(db, actor, loan.id, NS(kind="DRAWDOWN", txn_date=day(9), amount=D("300000"),
                                                    interest_portion=None, bank_account_id=bank.id, reference="LN-1"))
    instalment = loans.instalment(D("300000"), D("11.75"), 36)
    first = loans.schedule(D("300000"), D("11.75"), 36, day(9))[0]
    loans.record_transaction(db, actor, loan.id, NS(kind="REPAYMENT", txn_date=first["date"], amount=instalment,
                                                    interest_portion=first["interest"], bank_account_id=bank.id,
                                                    reference="LN-1 instalment 1"))

    # Payroll: two employees, last month's payroll
    from zeroklip.api.routes.payroll import EmployeeIn

    pension = db.execute(select(PayItem).where(PayItem.code == "PENSION")).scalar_one()
    medical = db.execute(select(PayItem).where(PayItem.code == "MEDICAL")).scalar_one()
    for number, first_name, last_name, id_number, salary, title, members in (
        ("EMP001", "Thandi", "Mokoena", "9001015009086", "62000", "Senior cloud security engineer", 2),
        ("EMP002", "Pieter", "van der Merwe", "9505055800089", "38500", "Security analyst", 1),
    ):
        payroll.save_employee(db, actor, EmployeeIn(
            employee_number=number, first_name=first_name, last_name=last_name, id_number=id_number,
            tax_number=None, email=f"{first_name.lower()}@company.example", job_title=title,
            department="Engineering", start_date=day(0) - timedelta(days=400), basic_salary=D(salary),
            medical_aid_members=members, bank_name="Capitec", branch_code="470010", bank_account_number="1234567890",
            pay_items=[{"pay_item_id": pension.id, "amount": money(D(salary) * D("0.075"))},
                       {"pay_item_id": medical.id, "amount": money(D("2850") * members)}]))
    run = payroll.create_run(db, actor, last_month_end.year, last_month_end.month, last_month_end)
    payroll.finalise(db, actor, run.id)
    payroll.pay_net_salaries(db, actor, run.id, bank.id, last_month_end)

    # Statement lines to match on the Banking page
    csv_text = "Date,Description,Amount,Balance\n" + "\n".join(
        f"{d.strftime('%Y/%m/%d')},{text},{amount}," for d, text, amount in (
            (day(28), "ACME RETAIL PTY LTD PAYMENT", "14490.00"),
            (day(31), "MONTHLY ACCOUNT FEE", "-385.00"),
            (day(31), "CREDIT INTEREST", "612.40"),
            (day(33), "UBER *TRIP", "-187.50"),
            (day(41), "TABLE MOUNTAIN ANALYTICS", "30000.00"),
        ))
    banking.import_statement(db, actor, bank.id, "fnb-statement.csv", csv_text.encode(), "csv")
    banking.auto_match(db, actor, bank.id)
    from zeroklip.models import BankRule

    db.add(BankRule(name="Uber trips", match_text="UBER", direction="OUT", account_id=acc["6210"],
                    tax_code_id=tax["P15"], payee="Uber", priority=10))

    # A recurring subscription invoice
    recurring.save(db, actor, NS(name="Acme - software subscription", frequency="MONTHLY",
                                 next_run_date=date(today.year, today.month, 1) + timedelta(days=32),
                                 end_date=None, auto_post=False, is_active=True,
                                 template=NS(party_id=customers["ACME"].id, doc_date=today, due_date=None,
                                             reference="Subscription", exchange_rate=None, tax_inclusive=False,
                                             notes=None, terms=None, reason=None, valid_tax_invoice=True,
                                             is_opening_balance=False, related_document_id=None,
                                             lines=[line("Software subscription", "1", "4500", "S15", item="SUB")])))

    # Budget
    budget = Budget(name=f"{year.name} operating budget", fiscal_year_id=year.id)
    db.add(budget)
    db.flush()
    for code, monthly in (("4000", "18000"), ("4010", "60000"), ("6140", "18500"), ("6160", "100500"),
                          ("5010", "28000"), ("6090", "2400")):
        for period in range(1, 13):
            db.add(BudgetLine(budget_id=budget.id, account_id=acc[code], period_number=period, amount=D(monthly)))
    db.flush()
    return {"customers": len(customers), "suppliers": len(suppliers), "start": start}
