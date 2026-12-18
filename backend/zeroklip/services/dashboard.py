"""Dashboard figures: cash, receivables, payables, VAT, profit, trends and alerts."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.models import (
    Account,
    BankAccount,
    CashbookEntry,
    Document,
    JournalEntry,
    Payment,
    StatementLine,
    VatReturn,
)
from zeroklip.money import ZERO
from zeroklip.sa.vat import efiling_due_date, period_containing
from zeroklip.services import allocations, balances, banking, periods, reports, vat
from zeroklip.services.company import extra_holidays, get_company, system_account


def summary(db: Session, today: date | None = None, include_banks: bool = True) -> dict:
    today = today or date.today()
    company = get_company(db)
    data: dict = {"today": today}
    if include_banks:
        banks = []
        for bank in db.execute(select(BankAccount).where(BankAccount.is_active.is_(True)).order_by(BankAccount.id)).scalars():
            last = banking.last_reconciled(db, bank.id)
            banks.append({"id": bank.id, "name": bank.name, "type": bank.account_type,
                          "balance": banking.gl_balance(db, bank, today),
                          "last_reconciled": last.statement_date if last else None,
                          "unmatched_lines": banking.unmatched_count(db, bank.id)})
        data["banks"] = banks
        data["cash"] = sum((b["balance"] for b in banks if b["type"] != "CREDIT_CARD"), ZERO)

    def open_total(doc_type: str) -> tuple:
        total = overdue = ZERO
        count_overdue = 0
        for doc in db.execute(select(Document).where(Document.doc_type == doc_type, Document.status == "POSTED")).scalars():
            left = allocations.outstanding(db, doc)
            if left <= 0:
                continue
            base_left = doc.base_total * left / doc.total if doc.total else ZERO
            total += base_left
            if doc.due_date and doc.due_date < today:
                overdue += base_left
                count_overdue += 1
        return round(total, 2), round(overdue, 2), count_overdue

    ar = open_total("INVOICE")
    ap = open_total("SUPPLIER_INVOICE")
    data["receivables"] = {"total": ar[0], "overdue": ar[1], "overdue_count": ar[2],
                           "ledger": balances.balance(db, system_account(db, "AR_CONTROL").id, as_at=today)}
    data["payables"] = {"total": ap[0], "overdue": ap[1], "overdue_count": ap[2],
                        "ledger": -balances.balance(db, system_account(db, "AP_CONTROL").id, as_at=today)}

    year = periods.year_for(db, today)
    if year:
        result = reports.profit(db, year.start_date, today)
        data["year"] = {"name": year.name, "start": year.start_date, "end": year.end_date,
                        "revenue": result["revenue"], "gross_profit": result["gross_profit"],
                        "profit": result["profit"]}
        accounts = {a.id: a for a in db.execute(select(Account)).scalars()}
        expenses = sorted(((v, accounts[k]) for k, v in result["values"].items()
                           if accounts[k].account_type == "EXPENSE" and v > 0), key=lambda x: -x[0])[:6]
        data["top_expenses"] = [{"account": f"{a.code} {a.name}", "amount": v} for v, a in expenses]
    trend = []
    y, m = today.year, today.month
    windows = []
    for _ in range(12):
        windows.insert(0, (y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    for y, m in windows:
        start = date(y, m, 1)
        end = periods.month_end(y, m)
        result = reports.profit(db, start, end)
        income = result["by_sub_type"].get("SALES", ZERO) + result["by_sub_type"].get("OTHER_INCOME", ZERO)
        expenses = sum((result["by_sub_type"].get(k, ZERO) for k in ("COST_OF_SALES", "OPERATING_EXPENSE",
                                                                    "DEPRECIATION", "FINANCE_COST")), ZERO)
        trend.append({"month": f"{y}-{m:02d}", "income": income, "expenses": expenses, "profit": income - expenses})
    data["trend"] = trend

    if company.vat_registered:
        start, end = period_containing(today, company.vat_category, company.financial_year_end_month)
        try:
            current = vat.compute(db, start, min(end, today))
            data["vat"] = {"period_start": start, "period_end": end, "payable_to_date": current["values"]["20"],
                           "due_date": efiling_due_date(end, extra_holidays(company))}
        except Exception:  # pragma: no cover - VAT accounts missing on a broken setup
            data["vat"] = None
        previous_end = start - timedelta(days=1)
        prev_start, prev_end = period_containing(previous_end, company.vat_category, company.financial_year_end_month)
        submitted = db.execute(select(VatReturn.id).where(VatReturn.period_start == prev_start,
                                                          VatReturn.status == "SUBMITTED")).first()
        data["vat_previous"] = {"period_start": prev_start, "period_end": prev_end, "submitted": bool(submitted),
                                "due_date": efiling_due_date(prev_end, extra_holidays(company))}

    alerts = []
    drafts = {
        "invoices": db.execute(select(func.count()).select_from(Document).where(Document.status == "DRAFT",
                                                                                Document.doc_type.in_(("INVOICE", "CREDIT_NOTE")))).scalar_one(),
        "supplier documents": db.execute(select(func.count()).select_from(Document).where(
            Document.status == "DRAFT", Document.doc_type.in_(("SUPPLIER_INVOICE", "SUPPLIER_CREDIT_NOTE")))).scalar_one(),
        "payments": db.execute(select(func.count()).select_from(Payment).where(Payment.status == "DRAFT")).scalar_one(),
        "cashbook entries": db.execute(select(func.count()).select_from(CashbookEntry).where(CashbookEntry.status == "DRAFT")).scalar_one(),
        "journals": db.execute(select(func.count()).select_from(JournalEntry).where(JournalEntry.status == "DRAFT")).scalar_one(),
    }
    for label, count in drafts.items():
        if count:
            alerts.append({"level": "info", "text": f"{count} draft {label if count > 1 else label.rstrip('s')} waiting to be posted"})
    unmatched = db.execute(select(func.count()).select_from(StatementLine).where(StatementLine.status == "UNMATCHED")).scalar_one()
    if unmatched:
        alerts.append({"level": "warning", "text": f"{unmatched} bank statement line{'s are' if unmatched > 1 else ' is'} not matched yet"})
    if ar[2]:
        alerts.append({"level": "warning", "text": f"{ar[2]} customer invoice{'s are' if ar[2] > 1 else ' is'} overdue (R {ar[1]})"})
    if data.get("vat_previous") and not data["vat_previous"]["submitted"] and data["vat_previous"]["due_date"] < today:
        alerts.append({"level": "danger", "text": "The VAT201 for the previous period is overdue on SARS eFiling"})
    next_month = periods.month_end(today.year, today.month) + timedelta(days=1)
    if periods.period_for(db, next_month + timedelta(days=31)) is None:
        alerts.append({"level": "warning", "text": "Create the next financial year before you need to post into it"})
    data["alerts"] = alerts
    return data
