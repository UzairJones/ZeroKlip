"""Financial reports.

Every report returns the same shape so the web app can show and export any of them:
  {"title", "subtitle", "columns": [{key, label, type}], "rows": [{"cells": {...}, "kind", "indent"}], "meta"}
Row kinds: header, line, subtotal, total, note. Column types: text, money, number, date, percent.

Retained earnings are derived: the balance sheet shows the retained earnings account
plus all profit of earlier financial years, and this year's profit separately.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.errors import Invalid, NotFound
from zeroklip.models import (
    Account,
    Budget,
    BudgetLine,
    CostCentre,
    Customer,
    Document,
    FiscalYear,
    FixedAsset,
    GLLine,
    GLTransaction,
    Item,
    Loan,
    Payment,
    Supplier,
    TaxAdjustment,
)
from zeroklip.money import ZERO, money
from zeroklip.sa import tax_tables
from zeroklip.services import allocations, assets, balances, loans, periods
from zeroklip.services.company import get_company

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def col(key: str, label: str, kind: str = "text") -> dict:
    return {"key": key, "label": label, "type": kind}


def row(cells: dict, kind: str = "line", indent: int = 0, link: dict | None = None) -> dict:
    data = {"cells": cells, "kind": kind, "indent": indent}
    if link:
        data["link"] = link
    return data


def report(title: str, columns: list[dict], rows: list[dict], subtitle: str | None = None, **meta) -> dict:
    return {"title": title, "subtitle": subtitle, "columns": columns, "rows": rows, "meta": meta}


def _accounts(db: Session) -> dict[int, Account]:
    return {a.id: a for a in db.execute(select(Account).order_by(Account.code)).scalars()}


def _year_start(db: Session, day: date) -> date | None:
    year = periods.year_for(db, day)
    return year.start_date if year else None


def _natural(account: Account, debit_positive: Decimal) -> Decimal:
    """Balance with the account's natural sign (assets/expenses debit, others credit)."""
    return debit_positive if account.account_type in ("ASSET", "EXPENSE") else -debit_positive


# ---------------------------------------------------------------- trial balance


def trial_balance(db: Session, as_at: date) -> dict:
    accounts = _accounts(db)
    fy_start = _year_start(db, as_at)
    all_time = balances.movements(db, end=as_at)
    ytd = balances.movements(db, start=fy_start, end=as_at) if fy_start else all_time
    prior_pl = ZERO
    if fy_start:
        before = balances.movements(db, end=fy_start - timedelta(days=1))
        prior_pl = sum((balances.net(v) for k, v in before.items()
                        if accounts[k].account_type in ("INCOME", "EXPENSE")), ZERO)
    rows = []
    total_debit = total_credit = ZERO
    for account in accounts.values():
        source = ytd if account.account_type in ("INCOME", "EXPENSE") else all_time
        value = balances.net(source.get(account.id))
        if account.system_key == "RETAINED_EARNINGS":
            value += prior_pl
        if value == 0:
            continue
        debit, credit = (value, ZERO) if value > 0 else (ZERO, -value)
        total_debit += debit
        total_credit += credit
        rows.append(row({"code": account.code, "name": account.name, "type": account.account_type.title(),
                         "debit": debit, "credit": credit},
                        link={"type": "account", "id": account.id}))
    rows.append(row({"name": "Totals", "debit": total_debit, "credit": total_credit}, "total"))
    return report("Trial balance", [col("code", "Account"), col("name", "Name"), col("type", "Type"),
                                    col("debit", "Debit", "money"), col("credit", "Credit", "money")], rows,
                  f"As at {as_at.isoformat()}" + (f" (income and expenses from {fy_start.isoformat()})" if fy_start else ""),
                  balanced=total_debit == total_credit)


# ---------------------------------------------------------------- income statement

IS_SECTIONS = (
    ("Revenue", ("SALES",), 1),
    ("Cost of sales", ("COST_OF_SALES",), -1),
    ("Other income", ("OTHER_INCOME",), 1),
    ("Operating expenses", ("OPERATING_EXPENSE", "DEPRECIATION"), -1),
    ("Finance costs", ("FINANCE_COST",), -1),
    ("Income tax expense", ("INCOME_TAX",), -1),
)


def _pl_values(db: Session, start: date, end: date, cost_centre_id: int | None) -> dict[int, Decimal]:
    accounts = _accounts(db)
    moves = balances.movements(db, start=start, end=end, cost_centre_id=cost_centre_id)
    result = {}
    for account_id, value in moves.items():
        account = accounts[account_id]
        if account.account_type == "INCOME":
            result[account_id] = value[1] - value[0]
        elif account.account_type == "EXPENSE":
            result[account_id] = value[0] - value[1]
    return result


def profit(db: Session, start: date, end: date, cost_centre_id: int | None = None) -> dict:
    accounts = _accounts(db)
    values = _pl_values(db, start, end, cost_centre_id)
    sums = defaultdict(lambda: ZERO)
    for account_id, value in values.items():
        sums[accounts[account_id].sub_type] += value
    revenue = sums["SALES"]
    gross = revenue - sums["COST_OF_SALES"]
    operating = gross + sums["OTHER_INCOME"] - sums["OPERATING_EXPENSE"] - sums["DEPRECIATION"]
    before_tax = operating - sums["FINANCE_COST"]
    after_tax = before_tax - sums["INCOME_TAX"]
    return {"revenue": revenue, "gross_profit": gross, "operating_profit": operating,
            "profit_before_tax": before_tax, "profit": after_tax, "by_sub_type": dict(sums), "values": values}


def income_statement(db: Session, start: date, end: date, compare_start: date | None = None,
                     compare_end: date | None = None, cost_centre_id: int | None = None) -> dict:
    accounts = _accounts(db)
    current = profit(db, start, end, cost_centre_id)
    previous = profit(db, compare_start, compare_end, cost_centre_id) if compare_start and compare_end else None
    columns = [col("name", "Line item"), col("current", f"{start.isoformat()} to {end.isoformat()}", "money")]
    if previous:
        columns.append(col("previous", f"{compare_start.isoformat()} to {compare_end.isoformat()}", "money"))
    rows = []

    def cells(name, cur, prev=None):
        data = {"name": name, "current": cur}
        if previous is not None:
            data["previous"] = prev
        return data

    totals_after = {"Cost of sales": ("Gross profit", "gross_profit"),
                    "Operating expenses": ("Operating profit", "operating_profit"),
                    "Finance costs": ("Profit before tax", "profit_before_tax"),
                    "Income tax expense": ("Profit for the period", "profit")}
    for title, sub_types, _sign in IS_SECTIONS:
        ids = [a.id for a in accounts.values() if a.sub_type in sub_types and
               (current["values"].get(a.id) or (previous and previous["values"].get(a.id)))]
        if ids:
            rows.append(row({"name": title}, "header"))
            section_cur = section_prev = ZERO
            for account_id in ids:
                cur = current["values"].get(account_id, ZERO)
                prev = previous["values"].get(account_id, ZERO) if previous else None
                section_cur += cur
                section_prev += prev or ZERO
                rows.append(row(cells(f"{accounts[account_id].code} {accounts[account_id].name}", cur, prev),
                                indent=1, link={"type": "account", "id": account_id}))
            rows.append(row(cells(f"Total {title.lower()}", section_cur, section_prev if previous else None), "subtotal"))
        if title in totals_after:
            label, key = totals_after[title]
            rows.append(row(cells(label, current[key], previous[key] if previous else None), "total"))
    subtitle = f"{start.isoformat()} to {end.isoformat()}"
    if cost_centre_id:
        centre = db.get(CostCentre, cost_centre_id)
        subtitle += f" - cost centre {centre.code} {centre.name}" if centre else ""
    return report("Income statement", columns, rows, subtitle, profit=current["profit"])


# ---------------------------------------------------------------- balance sheet


def _bs_values(db: Session, as_at: date) -> tuple[dict[int, Decimal], Decimal, Decimal]:
    """(debit-positive balances of BS accounts, prior years' profit, current year profit)."""
    accounts = _accounts(db)
    fy_start = _year_start(db, as_at)
    all_time = balances.movements(db, end=as_at)
    values = {}
    prior = current = ZERO
    for account_id, moves in all_time.items():
        account = accounts[account_id]
        if account.account_type in ("INCOME", "EXPENSE"):
            continue
        values[account_id] = balances.net(moves)
    if fy_start:
        before = balances.movements(db, end=fy_start - timedelta(days=1))
        prior = -sum((balances.net(v) for k, v in before.items() if accounts[k].account_type in ("INCOME", "EXPENSE")), ZERO)
        current = profit(db, fy_start, as_at)["profit"]
    else:
        current = profit(db, date(1900, 1, 1), as_at)["profit"]
    return values, prior, current


def balance_sheet(db: Session, as_at: date, compare: date | None = None) -> dict:
    accounts = _accounts(db)
    snapshots = [(as_at, *_bs_values(db, as_at))]
    if compare:
        snapshots.append((compare, *_bs_values(db, compare)))
    columns = [col("name", "Line item")] + [col(f"v{i}", f"{d.isoformat()}", "money") for i, (d, *_rest) in enumerate(snapshots)]
    rows = []

    def amount(account_id: int, index: int, natural: bool = True) -> Decimal:
        value = snapshots[index][1].get(account_id, ZERO)
        return _natural(accounts[account_id], value) if natural else value

    def section(title: str, groups: list[tuple[str, tuple[str, ...]]], indent=1) -> list[Decimal]:
        totals = [ZERO] * len(snapshots)
        rows.append(row({"name": title}, "header"))
        for label, sub_types in groups:
            ids = [a.id for a in accounts.values() if a.sub_type in sub_types and a.system_key not in ("RETAINED_EARNINGS",)
                   and any(amount(a.id, i) for i in range(len(snapshots)))]
            for account_id in ids:
                cells = {"name": f"{accounts[account_id].code} {accounts[account_id].name}"}
                for i in range(len(snapshots)):
                    value = amount(account_id, i)
                    if accounts[account_id].sub_type == "ACCUMULATED_DEPRECIATION":
                        value = snapshots[i][1].get(account_id, ZERO)  # shown negative (credit)
                    cells[f"v{i}"] = value
                    totals[i] += value
                rows.append(row(cells, indent=indent, link={"type": "account", "id": account_id}))
        return totals

    def vat_net(i: int) -> Decimal:
        return sum((v for k, v in snapshots[i][1].items() if accounts[k].sub_type == "VAT"), ZERO)

    # Assets
    non_current = section("Non-current assets", [("PPE", ("FIXED_ASSET", "ACCUMULATED_DEPRECIATION")),
                                                 ("Loans", ("LOAN_RECEIVABLE", "NON_CURRENT_ASSET"))])
    rows.append(row({"name": "Total non-current assets", **{f"v{i}": t for i, t in enumerate(non_current)}}, "subtotal"))
    current = section("Current assets", [("Inventory", ("INVENTORY",)), ("Receivables", ("RECEIVABLE",)),
                                         ("Other", ("CURRENT_ASSET", "TAX_ASSET")), ("Cash", ("BANK",))])
    vat_cells = {"name": "VAT receivable from SARS"}
    any_vat_asset = False
    for i in range(len(snapshots)):
        value = vat_net(i)
        vat_cells[f"v{i}"] = value if value > 0 else ZERO
        if value > 0:
            current[i] += value
            any_vat_asset = True
    if any_vat_asset:
        rows.append(row(vat_cells, indent=1))
    rows.append(row({"name": "Total current assets", **{f"v{i}": t for i, t in enumerate(current)}}, "subtotal"))
    total_assets = [a + b for a, b in zip(non_current, current)]
    rows.append(row({"name": "TOTAL ASSETS", **{f"v{i}": t for i, t in enumerate(total_assets)}}, "total"))

    # Equity
    equity = section("Equity", [("Capital", ("SHARE_CAPITAL", "OTHER_EQUITY", "DIVIDENDS"))])
    retained = next((a for a in accounts.values() if a.system_key == "RETAINED_EARNINGS"), None)
    re_cells = {"name": "Retained earnings (prior years)"}
    cy_cells = {"name": "Profit for the current year"}
    for i, (_d, values, prior, cur) in enumerate(snapshots):
        re_value = (-values.get(retained.id, ZERO) if retained else ZERO) + prior
        re_cells[f"v{i}"] = re_value
        cy_cells[f"v{i}"] = cur
        equity[i] += re_value + cur
    rows.append(row(re_cells, indent=1))
    rows.append(row(cy_cells, indent=1))
    rows.append(row({"name": "Total equity", **{f"v{i}": t for i, t in enumerate(equity)}}, "subtotal"))

    # Liabilities
    non_current_l = section("Non-current liabilities", [("Loans", ("NON_CURRENT_LIABILITY",))])
    rows.append(row({"name": "Total non-current liabilities", **{f"v{i}": t for i, t in enumerate(non_current_l)}}, "subtotal"))
    current_l = section("Current liabilities", [("Payables", ("PAYABLE", "CREDIT_CARD", "CURRENT_LIABILITY",
                                                              "PAYROLL_LIABILITY", "TAX_LIABILITY"))])
    vat_l = {"name": "VAT payable to SARS"}
    any_vat_liability = False
    for i in range(len(snapshots)):
        value = vat_net(i)
        vat_l[f"v{i}"] = -value if value < 0 else ZERO
        if value < 0:
            current_l[i] += -value
            any_vat_liability = True
    if any_vat_liability:
        rows.append(row(vat_l, indent=1))
    rows.append(row({"name": "Total current liabilities", **{f"v{i}": t for i, t in enumerate(current_l)}}, "subtotal"))
    total_el = [e + n + c for e, n, c in zip(equity, non_current_l, current_l)]
    rows.append(row({"name": "TOTAL EQUITY AND LIABILITIES", **{f"v{i}": t for i, t in enumerate(total_el)}}, "total"))
    balanced = all(a == b for a, b in zip(total_assets, total_el))
    if not balanced:
        rows.append(row({"name": "Out of balance - check opening balances and the suspense account",
                         **{f"v{i}": a - b for i, (a, b) in enumerate(zip(total_assets, total_el))}}, "note"))
    return report("Balance sheet (statement of financial position)", columns, rows, f"As at {as_at.isoformat()}",
                  balanced=balanced)


# ---------------------------------------------------------------- cash flow (direct method)

CASH_FLOW_LINES = {
    "receipts": ("Operating", "Cash receipts from customers"),
    "suppliers": ("Operating", "Cash paid to suppliers"),
    "employees": ("Operating", "Cash paid to employees (net pay, PAYE, UIF, SDL, funds)"),
    "taxes": ("Operating", "VAT and income tax paid to SARS (net)"),
    "interest_paid": ("Operating", "Interest paid"),
    "interest_received": ("Operating", "Interest received"),
    "ppe": ("Investing", "Purchase and sale of property, plant and equipment"),
    "loans_out": ("Investing", "Loans advanced and repaid to us"),
    "borrowings": ("Financing", "Loans raised and repaid"),
    "equity": ("Financing", "Shares issued"),
    "dividends": ("Financing", "Dividends paid"),
    "other_equity": ("Financing", "Other equity movements"),
}


def _cash_category(account: Account) -> str:
    key, sub = account.system_key, account.sub_type
    if key == "INTEREST_INCOME":
        return "interest_received"
    if key == "ASSET_DISPOSAL" or sub in ("FIXED_ASSET", "ACCUMULATED_DEPRECIATION", "NON_CURRENT_ASSET"):
        return "ppe"
    if sub in ("SALES", "OTHER_INCOME", "RECEIVABLE"):
        return "receipts"
    if sub == "PAYROLL_LIABILITY" or key in ("SALARIES_EXPENSE", "UIF_EXPENSE", "SDL_EXPENSE", "EMPLOYER_CONTRIB_EXPENSE"):
        return "employees"
    if sub in ("VAT", "TAX_ASSET", "TAX_LIABILITY", "INCOME_TAX"):
        return "taxes"
    if sub == "FINANCE_COST":
        return "interest_paid"
    if sub == "LOAN_RECEIVABLE":
        return "loans_out"
    if sub == "NON_CURRENT_LIABILITY":
        return "borrowings"
    if sub == "SHARE_CAPITAL":
        return "equity"
    if sub == "DIVIDENDS":
        return "dividends"
    if sub in ("RETAINED_EARNINGS", "OTHER_EQUITY"):
        return "other_equity"
    return "suppliers"


def cash_flow(db: Session, start: date, end: date) -> dict:
    accounts = _accounts(db)
    bank_ids = {a.id for a in accounts.values() if a.sub_type == "BANK"}
    flows = defaultdict(lambda: ZERO)
    opening_takeon = ZERO
    txn_ids = select(GLLine.transaction_id).join(GLTransaction).where(
        GLLine.account_id.in_(bank_ids), GLTransaction.txn_date >= start, GLTransaction.txn_date <= end)
    by_txn: dict[int, list[GLLine]] = defaultdict(list)
    for line in db.execute(select(GLLine).where(GLLine.transaction_id.in_(txn_ids))).scalars():
        by_txn[line.transaction_id].append(line)
    for txn_id, lines in by_txn.items():
        txn = db.get(GLTransaction, txn_id)
        if txn.source_type == "opening":  # take-on balances are opening cash, not a cash flow
            opening_takeon += sum((l.debit - l.credit for l in lines if l.account_id in bank_ids), ZERO)
            continue
        others = [l for l in lines if l.account_id not in bank_ids]
        non_vat = [l for l in others if accounts[l.account_id].sub_type != "VAT"]
        # VAT inside a supplier/customer payment belongs with that payment, not with "taxes paid".
        vat_home = (_cash_category(accounts[max(non_vat, key=lambda l: abs(l.debit - l.credit)).account_id])
                    if non_vat else "taxes")
        for line in others:
            category = vat_home if accounts[line.account_id].sub_type == "VAT" else _cash_category(accounts[line.account_id])
            flows[category] += line.credit - line.debit
    opening = sum((balances.balance(db, i, as_at=start - timedelta(days=1)) for i in bank_ids), ZERO) + opening_takeon
    closing = sum((balances.balance(db, i, as_at=end) for i in bank_ids), ZERO)
    rows = []
    net_total = ZERO
    for section in ("Operating", "Investing", "Financing"):
        rows.append(row({"name": f"Cash flows from {section.lower()} activities"}, "header"))
        subtotal = ZERO
        for key, (sec, label) in CASH_FLOW_LINES.items():
            if sec == section and flows.get(key):
                rows.append(row({"name": label, "amount": flows[key]}, indent=1))
                subtotal += flows[key]
        rows.append(row({"name": f"Net cash from {section.lower()} activities", "amount": subtotal}, "subtotal"))
        net_total += subtotal
    rows.append(row({"name": "Net increase/(decrease) in cash", "amount": net_total}, "total"))
    rows.append(row({"name": "Cash at the beginning of the period", "amount": opening}))
    rows.append(row({"name": "Cash at the end of the period", "amount": closing}, "total"))
    return report("Cash flow statement (direct method)", [col("name", "Line item"), col("amount", "Amount", "money")],
                  rows, f"{start.isoformat()} to {end.isoformat()}", reconciles=opening + net_total == closing)


# ---------------------------------------------------------------- general ledger


def general_ledger(db: Session, start: date, end: date, account_id: int | None = None) -> dict:
    accounts = _accounts(db)
    ids = [account_id] if account_id else [a.id for a in accounts.values()]
    rows = []
    for aid in ids:
        account = accounts.get(aid)
        if account is None:
            raise NotFound("Account not found")
        if account.account_type in ("INCOME", "EXPENSE"):
            fy_start = _year_start(db, start) or start
            opening = balances.balance(db, aid, as_at=start - timedelta(days=1), start=fy_start) if fy_start < start else ZERO
        else:
            opening = balances.balance(db, aid, as_at=start - timedelta(days=1))
        lines = db.execute(select(GLLine, GLTransaction).join(GLTransaction).where(
            GLLine.account_id == aid, GLTransaction.txn_date >= start, GLTransaction.txn_date <= end)
            .order_by(GLTransaction.txn_date, GLTransaction.id, GLLine.line_no)).all()
        if not lines and opening == 0 and account_id is None:
            continue
        rows.append(row({"description": f"{account.code} {account.name}"}, "header"))
        rows.append(row({"description": "Opening balance", "balance": opening}, indent=1))
        running = opening
        for line, txn in lines:
            running += line.debit - line.credit
            rows.append(row({"date": txn.txn_date, "txn": txn.id, "reference": txn.reference,
                             "description": line.description or txn.description, "debit": line.debit,
                             "credit": line.credit, "balance": running}, indent=1,
                            link={"type": "gl_transaction", "id": txn.id}))
        rows.append(row({"description": "Closing balance", "balance": running}, "subtotal"))
    return report("General ledger", [col("date", "Date", "date"), col("txn", "Journal #", "number"),
                                     col("reference", "Reference"), col("description", "Description"),
                                     col("debit", "Debit", "money"), col("credit", "Credit", "money"),
                                     col("balance", "Balance", "money")], rows,
                  f"{start.isoformat()} to {end.isoformat()}")


# ---------------------------------------------------------------- ageing and statements

BUCKETS = (("current", "Current", 0, 30), ("d30", "31-60 days", 31, 60), ("d60", "61-90 days", 61, 90),
           ("d90", "91-120 days", 91, 120), ("d120", "120+ days", 121, 100000))


def _items_as_at(db: Session, kind: str, party_id: int, as_at: date) -> list[dict]:
    result = []
    for item in allocations.open_items(db, kind, party_id, include_settled=True):
        if item["date"] > as_at:
            continue
        obj = allocations.load(db, item["type"], item["id"])
        left = allocations.outstanding(db, obj, as_at)
        if left == 0:
            continue
        base = allocations.base_of(obj)
        amount = allocations.amount_of(obj)
        base_left = money(base * left / amount) if amount else ZERO
        result.append({**item, "outstanding": left, "base_outstanding": base_left})
    return result


def ageing(db: Session, kind: str, as_at: date) -> dict:
    company = get_company(db)
    model = Customer if kind == "customer" else Supplier
    rows = []
    totals = defaultdict(lambda: ZERO)
    for party in db.execute(select(model).order_by(model.name)).scalars():
        items = _items_as_at(db, kind, party.id, as_at)
        if not items:
            continue
        buckets = defaultdict(lambda: ZERO)
        for item in items:
            anchor = item["due_date"] if company.aging_basis == "due_date" and item["due_date"] else item["date"]
            days = (as_at - anchor).days
            key = next((k for k, _l, lo, hi in BUCKETS if lo <= max(days, 0) <= hi), "current")
            buckets[key] += item["base_outstanding"] * item["sign"]
        total = sum(buckets.values(), ZERO)
        cells = {"code": party.code, "name": party.name, "currency": party.currency_code, "total": total,
                 **{k: buckets[k] for k, *_ in BUCKETS}}
        rows.append(row(cells, link={"type": kind, "id": party.id}))
        for key, value in cells.items():
            if key not in ("code", "name", "currency"):
                totals[key] += value
    rows.append(row({"name": "Totals", **totals}, "total"))
    from zeroklip.services.company import system_account

    control = system_account(db, "AR_CONTROL" if kind == "customer" else "AP_CONTROL")
    ledger = balances.balance(db, control.id, as_at=as_at)
    ledger = ledger if kind == "customer" else -ledger
    title = "Aged receivables (debtors age analysis)" if kind == "customer" else "Aged payables (creditors age analysis)"
    return report(title, [col("code", "Code"), col("name", "Name"), col("currency", "Cur.")] +
                  [col(k, label, "money") for k, label, *_ in BUCKETS] + [col("total", "Total (R)", "money")], rows,
                  f"As at {as_at.isoformat()}, aged by {company.aging_basis.replace('_', ' ')}; amounts in rand",
                  control_account_balance=ledger, reconciles=money(totals["total"]) == money(ledger))


def statement(db: Session, kind: str, party_id: int, start: date, end: date) -> dict:
    model = Customer if kind == "customer" else Supplier
    party = db.get(model, party_id)
    if party is None:
        raise NotFound(f"{kind.capitalize()} not found")
    events = []
    party_col = Document.customer_id if kind == "customer" else Document.supplier_id
    for doc in db.execute(select(Document).where(party_col == party.id, Document.status == "POSTED",
                                                 Document.doc_type.in_(allocations.SOURCE_DOCS[kind] | allocations.TARGET_DOCS[kind]))).scalars():
        sign = 1 if doc.doc_type in allocations.TARGET_DOCS[kind] else -1
        label = {"INVOICE": "Invoice", "CREDIT_NOTE": "Credit note", "WRITE_OFF": "Written off",
                 "SUPPLIER_INVOICE": "Invoice", "SUPPLIER_CREDIT_NOTE": "Credit note"}[doc.doc_type]
        events.append((doc.doc_date, f"{label} {doc.number}", doc.reference, sign * doc.total))
    pay_col = Payment.customer_id if kind == "customer" else Payment.supplier_id
    for payment in db.execute(select(Payment).where(pay_col == party.id, Payment.status.in_(("POSTED", "REVERSED")))).scalars():
        sign = 1 if payment.kind in allocations.TARGET_PAYMENTS[kind] else -1
        label = {"RECEIPT": "Payment received", "CUSTOMER_REFUND": "Refund paid", "SUPPLIER_PAYMENT": "Payment made",
                 "SUPPLIER_REFUND": "Refund received"}[payment.kind]
        events.append((payment.pay_date, f"{label} {payment.number}", payment.reference, sign * payment.amount))
        if payment.status == "REVERSED" and payment.reversal_gl_transaction_id:
            reversal = db.get(GLTransaction, payment.reversal_gl_transaction_id)
            events.append((reversal.txn_date, f"Reversal of {payment.number}", None, -sign * payment.amount))
    events.sort(key=lambda e: e[0])
    opening = sum((e[3] for e in events if e[0] < start), ZERO)
    rows = [row({"date": start, "description": "Opening balance", "balance": opening})]
    running = opening
    for when, description, reference, amount in events:
        if start <= when <= end:
            running += amount
            rows.append(row({"date": when, "description": description, "reference": reference,
                             "debit": amount if amount > 0 else None, "credit": -amount if amount < 0 else None,
                             "balance": running}))
    rows.append(row({"description": "Closing balance", "balance": running}, "total"))
    buckets = defaultdict(lambda: ZERO)
    for item in _items_as_at(db, kind, party.id, end):
        days = (end - item["date"]).days
        key = next((k for k, _l, lo, hi in BUCKETS if lo <= max(days, 0) <= hi), "current")
        buckets[key] += item["outstanding"] * item["sign"]
    return report(f"Statement - {party.name}", [col("date", "Date", "date"), col("description", "Transaction"),
                                                 col("reference", "Reference"), col("debit", "Debit", "money"),
                                                 col("credit", "Credit", "money"), col("balance", "Balance", "money")],
                  rows, f"{start.isoformat()} to {end.isoformat()} - amounts in {party.currency_code}",
                  party={"code": party.code, "name": party.name, "address": party.address, "city": party.city,
                         "postal_code": party.postal_code, "vat_number": party.vat_number,
                         "currency": party.currency_code, "email": party.email},
                  ageing={label: buckets[k] for k, label, *_ in BUCKETS}, closing=running)


# ---------------------------------------------------------------- analysis


def sales_analysis(db: Session, start: date, end: date, by: str = "customer", purchases: bool = False) -> dict:
    types = ("SUPPLIER_INVOICE", "SUPPLIER_CREDIT_NOTE") if purchases else ("INVOICE", "CREDIT_NOTE")
    docs = db.execute(select(Document).where(Document.doc_type.in_(types), Document.status == "POSTED",
                                             Document.doc_date >= start, Document.doc_date <= end,
                                             Document.is_opening_balance.is_(False))).scalars().all()
    groups: dict[str, dict] = {}
    for doc in docs:
        sign = Decimal(-1) if doc.doc_type.endswith("CREDIT_NOTE") else Decimal(1)
        if by in ("customer", "supplier"):
            key = doc.party_name or "-"
            entries = [(key, doc.base_subtotal, doc.base_tax, ZERO)]
        elif by == "month":
            key = f"{doc.doc_date.year}-{doc.doc_date.month:02d}"
            entries = [(key, doc.base_subtotal, doc.base_tax, ZERO)]
        else:  # item
            entries = []
            for line in doc.lines:
                name = db.get(Item, line.item_id).name if line.item_id else (line.description[:60] or "-")
                entries.append((name, line.base_subtotal, line.base_tax, line.quantity))
        for key, net, tax, qty in entries:
            group = groups.setdefault(key, {"name": key, "count": 0, "quantity": ZERO, "net": ZERO, "vat": ZERO})
            group["count"] += 1
            group["quantity"] += sign * qty
            group["net"] += sign * net
            group["vat"] += sign * tax
    ordered = sorted(groups.values(), key=lambda g: g["name"] if by == "month" else -g["net"])
    rows = [row({**g, "gross": g["net"] + g["vat"]}) for g in ordered]
    total_net = sum((g["net"] for g in groups.values()), ZERO)
    total_vat = sum((g["vat"] for g in groups.values()), ZERO)
    rows.append(row({"name": "Totals", "net": total_net, "vat": total_vat, "gross": total_net + total_vat}, "total"))
    columns = [col("name", by.capitalize()), col("count", "Documents", "number")]
    if by == "item":
        columns.append(col("quantity", "Quantity", "number"))
    columns += [col("net", "Excl. VAT (R)", "money"), col("vat", "VAT (R)", "money"), col("gross", "Incl. VAT (R)", "money")]
    title = ("Purchases" if purchases else "Sales") + f" by {by}"
    return report(title, columns, rows, f"{start.isoformat()} to {end.isoformat()} (net of credit notes)")


def expense_trend(db: Session, end: date, months: int = 12) -> dict:
    accounts = _accounts(db)
    y, m = end.year, end.month
    windows = []
    for _ in range(months):
        windows.insert(0, (date(y, m, 1), periods.month_end(y, m)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    data = defaultdict(dict)
    for index, (s, e) in enumerate(windows):
        for account_id, value in _pl_values(db, s, e, None).items():
            if accounts[account_id].account_type == "EXPENSE":
                data[account_id][index] = value
    rows = []
    month_totals = [ZERO] * months
    for account_id in sorted(data, key=lambda a: accounts[a].code):
        cells = {"name": f"{accounts[account_id].code} {accounts[account_id].name}"}
        total = ZERO
        for index in range(months):
            value = data[account_id].get(index, ZERO)
            cells[f"m{index}"] = value
            month_totals[index] += value
            total += value
        cells["total"] = total
        rows.append(row(cells, link={"type": "account", "id": account_id}))
    rows.append(row({"name": "Totals", **{f"m{i}": v for i, v in enumerate(month_totals)}, "total": sum(month_totals, ZERO)}, "total"))
    columns = [col("name", "Expense account")] + [col(f"m{i}", f"{MONTHS[s.month - 1]} {s.year % 100:02d}", "money")
                                                  for i, (s, _e) in enumerate(windows)] + [col("total", "Total", "money")]
    return report("Expense analysis (12 months)", columns, rows, f"{windows[0][0].isoformat()} to {end.isoformat()}")


def budget_vs_actual(db: Session, budget_id: int, period_from: int = 1, period_to: int = 12) -> dict:
    budget = db.get(Budget, budget_id)
    if budget is None:
        raise NotFound("Budget not found")
    year = db.get(FiscalYear, budget.fiscal_year_id)
    plist = [p for p in year.periods if period_from <= p.number <= period_to]
    if not plist:
        raise Invalid("Choose periods 1-12")
    start, end = plist[0].start_date, plist[-1].end_date
    accounts = _accounts(db)
    actual = _pl_values(db, start, end, None)
    budgeted = defaultdict(lambda: ZERO)
    for line in db.execute(select(BudgetLine).where(BudgetLine.budget_id == budget.id,
                                                    BudgetLine.period_number >= period_from,
                                                    BudgetLine.period_number <= period_to)).scalars():
        budgeted[line.account_id] += line.amount
    rows = []
    totals = {"INCOME": [ZERO, ZERO], "EXPENSE": [ZERO, ZERO]}
    for account_type, title in (("INCOME", "Income"), ("EXPENSE", "Expenses")):
        ids = sorted({a for a in set(actual) | set(budgeted) if accounts[a].account_type == account_type},
                     key=lambda a: accounts[a].code)
        if not ids:
            continue
        rows.append(row({"name": title}, "header"))
        for account_id in ids:
            act, bud = actual.get(account_id, ZERO), budgeted.get(account_id, ZERO)
            variance = act - bud if account_type == "INCOME" else bud - act
            pct = (variance / bud * 100).quantize(Decimal("0.1")) if bud else None
            rows.append(row({"name": f"{accounts[account_id].code} {accounts[account_id].name}", "actual": act,
                             "budget": bud, "variance": variance, "percent": pct}, indent=1))
            totals[account_type][0] += act
            totals[account_type][1] += bud
        act, bud = totals[account_type]
        rows.append(row({"name": f"Total {title.lower()}", "actual": act, "budget": bud,
                         "variance": act - bud if account_type == "INCOME" else bud - act}, "subtotal"))
    net_actual = totals["INCOME"][0] - totals["EXPENSE"][0]
    net_budget = totals["INCOME"][1] - totals["EXPENSE"][1]
    rows.append(row({"name": "Net profit", "actual": net_actual, "budget": net_budget,
                     "variance": net_actual - net_budget}, "total"))
    return report(f"Budget vs actual - {budget.name}", [col("name", "Account"), col("actual", "Actual", "money"),
                                                         col("budget", "Budget", "money"),
                                                         col("variance", "Variance (favourable +)", "money"),
                                                         col("percent", "Var. %", "percent")], rows,
                  f"{year.name} periods {period_from}-{period_to} ({start.isoformat()} to {end.isoformat()})")


# ---------------------------------------------------------------- registers


def asset_register(db: Session, as_at: date) -> dict:
    rows = []
    totals = defaultdict(lambda: ZERO)
    for asset in db.execute(select(FixedAsset).where(FixedAsset.acquisition_date <= as_at)
                            .order_by(FixedAsset.asset_number)).scalars():
        disposed = asset.disposal_date is not None and asset.disposal_date <= as_at
        accumulated = assets.accumulated(db, asset, as_at)
        cost = ZERO if disposed else asset.cost
        acc = ZERO if disposed else accumulated
        cells = {"number": asset.asset_number, "name": asset.name, "category": asset.category_id,
                 "acquired": asset.acquisition_date, "cost": cost, "accumulated": acc, "book_value": cost - acc,
                 "status": "Disposed " + asset.disposal_date.isoformat() if disposed else asset.status.title(),
                 "location": asset.location}
        rows.append(row(cells, link={"type": "asset", "id": asset.id}))
        for key in ("cost", "accumulated", "book_value"):
            totals[key] += cells[key]
    from zeroklip.models import AssetCategory

    names = {c.id: c.name for c in db.execute(select(AssetCategory)).scalars()}
    for r in rows:
        r["cells"]["category"] = names.get(r["cells"]["category"], "")
    rows.append(row({"name": "Totals", **totals}, "total"))
    return report("Fixed asset register", [col("number", "Asset #"), col("name", "Description"),
                                           col("category", "Category"), col("acquired", "Acquired", "date"),
                                           col("cost", "Cost", "money"), col("accumulated", "Acc. depreciation", "money"),
                                           col("book_value", "Book value", "money"), col("status", "Status"),
                                           col("location", "Location")], rows, f"As at {as_at.isoformat()}")


def stock_valuation(db: Session) -> dict:
    from zeroklip.services.company import system_account

    rows = []
    total = ZERO
    for item in db.execute(select(Item).where(Item.item_type == "STOCK").order_by(Item.code)).scalars():
        value = money(item.quantity_on_hand * item.average_cost)
        total += value
        rows.append(row({"code": item.code, "name": item.name, "quantity": item.quantity_on_hand,
                         "unit_cost": item.average_cost, "value": value,
                         "reorder": "Reorder" if item.reorder_level is not None and item.quantity_on_hand <= item.reorder_level else ""}))
    ledger = balances.balance(db, system_account(db, "INVENTORY").id)
    rows.append(row({"name": "Total", "value": total}, "total"))
    return report("Stock valuation (weighted average cost)", [
        col("code", "Code"), col("name", "Item"), col("quantity", "On hand", "number"),
        col("unit_cost", "Average cost", "number"), col("value", "Value", "money"), col("reorder", "")], rows,
        f"Inventory ledger balance: R {ledger}", ledger_balance=ledger, reconciles=ledger == total)


def loan_summary(db: Session, as_at: date) -> dict:
    rows = []
    totals = defaultdict(lambda: ZERO)
    for loan in db.execute(select(Loan).order_by(Loan.direction, Loan.name)).scalars():
        owed = loans.balance(db, loan, as_at)
        current = loans.current_portion(db, loan, as_at) if loan.status == "ACTIVE" else ZERO
        cells = {"name": loan.name, "lender": loan.lender, "direction": "Owed by us" if loan.direction == "PAYABLE" else "Owed to us",
                 "rate": loan.interest_rate, "balance": owed, "current": current, "non_current": owed - current,
                 "status": loan.status.title(), "connected": "Yes" if loan.is_connected_party else ""}
        rows.append(row(cells, link={"type": "loan", "id": loan.id}))
        if loan.direction == "PAYABLE":
            for key in ("balance", "current", "non_current"):
                totals[key] += cells[key]
    rows.append(row({"name": "Total owed by us", **totals}, "total"))
    return report("Loans and borrowings", [col("name", "Loan"), col("lender", "Counterparty"), col("direction", "Type"),
                                           col("rate", "Rate %", "number"), col("balance", "Balance", "money"),
                                           col("current", "Due within 12 months", "money"),
                                           col("non_current", "Due after 12 months", "money"), col("status", "Status"),
                                           col("connected", "Connected party")], rows, f"As at {as_at.isoformat()}")


def assessment_year(end: date) -> int:
    """SARS company rate tables are labelled by the tax year ending 28/29 Feb that covers year-ends 1 Apr - 31 Mar."""
    return end.year if end.month <= 3 else end.year + 1


def income_tax_estimate(db: Session, year_id: int) -> dict:
    company = get_company(db)
    year = db.get(FiscalYear, year_id)
    if year is None:
        raise NotFound("Financial year not found")
    accounts = _accounts(db)
    result = profit(db, year.start_date, year.end_date)
    values = result["values"]
    before_tax = result["profit_before_tax"]
    depreciation = result["by_sub_type"].get("DEPRECIATION", ZERO)
    non_deductible = sum((v for k, v in values.items() if accounts[k].tax_non_deductible and
                          accounts[k].sub_type != "INCOME_TAX" and accounts[k].account_type == "EXPENSE"), ZERO)
    disposal_account = next((a for a in accounts.values() if a.system_key == "ASSET_DISPOSAL"), None)
    disposal_result = values.get(disposal_account.id, ZERO) if disposal_account else ZERO  # income-positive
    schedule = assets.tax_schedule(db, year)
    wear_and_tear = schedule["totals"].get("allowance", ZERO)
    recoupments = schedule["totals"].get("recoupment", ZERO)
    scrapping = schedule["totals"].get("scrapping_allowance", ZERO)
    manual = db.execute(select(TaxAdjustment).where(TaxAdjustment.fiscal_year_id == year.id)).scalars().all()
    rows = [row({"name": "Profit before tax (per income statement)", "amount": before_tax}),
            row({"name": "Add: accounting depreciation", "amount": depreciation}, indent=1),
            row({"name": "Add: non-deductible expenses (accounts marked non-deductible)", "amount": non_deductible}, indent=1),
            row({"name": "Less: accounting (profit)/loss on asset disposals", "amount": -disposal_result}, indent=1),
            row({"name": "Less: wear-and-tear allowances (s11(e), SARS IN47)", "amount": -wear_and_tear}, indent=1),
            row({"name": "Add: recoupments on disposals (s8(4)(a))", "amount": recoupments}, indent=1),
            row({"name": "Less: scrapping allowances (s11(o))", "amount": -scrapping}, indent=1)]
    taxable = before_tax + depreciation + non_deductible - disposal_result - wear_and_tear + recoupments - scrapping
    for adjustment in manual:
        rows.append(row({"name": f"Adjustment: {adjustment.description}", "amount": adjustment.amount}, indent=1))
        taxable += adjustment.amount
    rows.append(row({"name": "Taxable income before assessed loss", "amount": taxable}, "subtotal"))
    loss_bf = company.assessed_loss_brought_forward or ZERO
    used = min(loss_bf, max(taxable, ZERO))
    rows.append(row({"name": "Less: assessed loss brought forward (set in Settings)", "amount": -used}, indent=1))
    taxable_after = taxable - used
    loss_cf = (loss_bf - used) + (-taxable_after if taxable_after < 0 else ZERO)
    taxable_final = max(taxable_after, ZERO)
    rows.append(row({"name": "Taxable income", "amount": taxable_final}, "subtotal"))
    tax_year = assessment_year(year.end_date)
    try:
        tax = money(tax_tables.company_tax(taxable_final, tax_year, company.small_business_corporation))
        basis = "small business corporation table" if company.small_business_corporation else "27% company rate"
    except LookupError:
        tax, basis = money(taxable_final * Decimal("0.27")), "27% (no table for this year yet)"
    rows.append(row({"name": f"Normal tax ({basis})", "amount": tax}, "total"))
    from zeroklip.services.company import system_account

    provisional = balances.movements(db, start=year.start_date, end=year.end_date + timedelta(days=210),
                                     account_ids=[system_account(db, "PROVISIONAL_TAX").id])
    paid = sum((v[0] for v in provisional.values()), ZERO)
    rows.append(row({"name": "Less: provisional tax paid (debits to 1450 within the year and 7 months after)",
                     "amount": -paid}, indent=1))
    rows.append(row({"name": "Estimated balance payable/(refundable)", "amount": tax - paid}, "total"))
    rows.append(row({"name": f"Assessed loss carried forward: R {loss_cf}"}, "note"))
    rows.append(row({"name": "IRP6 guide: 1st payment = half of the estimated tax for the year; 2nd payment = the "
                             "estimated tax less the 1st payment. Confirm the estimate with your tax practitioner."}, "note"))
    return report("Income tax estimate (company)", [col("name", "Line item"), col("amount", "Amount", "money")],
                  rows, f"{year.name}: {year.start_date.isoformat()} to {year.end_date.isoformat()}",
                  taxable_income=taxable_final, tax=tax, provisional_paid=paid, first_irp6=money(tax / 2))
