"""Loans payable (bank loans, director/shareholder loans) and receivable.

Each loan has its own ledger account, so the loan balance and the general
ledger always agree. Interest can be charged to the loan (capitalised, as
banks do) or split out of each repayment.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Account, BankAccount, Loan, LoanTransaction
from zeroklip.money import ZERO, money
from zeroklip.services import balances, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import system_account


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    last = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)).day
    return date(year, month, min(day.day, last))


def instalment(principal: Decimal, annual_rate: Decimal, months: int) -> Decimal:
    if months <= 0:
        raise Invalid("The term must be at least one month")
    rate = annual_rate / Decimal(1200)
    if rate == 0:
        return money(principal / months)
    factor = (1 + rate) ** months
    return money(principal * rate * factor / (factor - 1))


def schedule(principal: Decimal, annual_rate: Decimal, months: int, start: date,
             payment: Decimal | None = None) -> list[dict]:
    """Annuity (equal instalment) amortisation schedule, interest monthly in arrears."""
    rate = annual_rate / Decimal(1200)
    payment = payment or instalment(principal, annual_rate, months)
    balance = money(principal)
    rows = []
    for number in range(1, months + 1):
        if balance <= 0:
            break
        interest = money(balance * rate)
        capital = payment - interest
        if number == months or capital > balance:
            capital = balance
        if capital < 0:
            raise Invalid("The instalment does not cover the interest; increase it")
        rows.append({"number": number, "date": add_months(start, number), "opening": balance,
                     "payment": capital + interest, "interest": interest, "capital": capital,
                     "closing": balance - capital})
        balance -= capital
    return rows


def balance(db: Session, loan: Loan, as_at: date | None = None) -> Decimal:
    """Amount owed (payable) or owed to us (receivable), from the loan's ledger account."""
    value = balances.balance(db, loan.account_id, as_at=as_at)
    return -value if loan.direction == "PAYABLE" else value


def create_loan(db: Session, actor: Actor, data) -> Loan:
    if data.direction not in ("PAYABLE", "RECEIVABLE"):
        raise Invalid("Direction is PAYABLE (we borrowed) or RECEIVABLE (we lent)")
    if data.account_id:
        account = db.get(Account, data.account_id)
        wanted = ("NON_CURRENT_LIABILITY", "CURRENT_LIABILITY") if data.direction == "PAYABLE" else \
            ("LOAN_RECEIVABLE", "NON_CURRENT_ASSET", "CURRENT_ASSET")
        if account is None or account.sub_type not in wanted:
            raise Invalid("Choose a liability account for a loan payable, or an asset account for a loan receivable")
        if db.execute(select(Loan.id).where(Loan.account_id == account.id)).first():
            raise Conflict("That ledger account already belongs to another loan; each loan needs its own")
    else:
        payable = data.direction == "PAYABLE"
        first, last = (2601, 2699) if payable else (1301, 1399)
        codes = set(db.execute(select(Account.code)).scalars())
        code = next((str(n) for n in range(first, last + 1) if str(n) not in codes), None)
        if code is None:
            raise Conflict("No free ledger code for a new loan account; create the account first")
        account = Account(code=code, name=f"Loan - {data.name}"[:120],
                          account_type="LIABILITY" if payable else "ASSET",
                          sub_type="NON_CURRENT_LIABILITY" if payable else "LOAN_RECEIVABLE")
        db.add(account)
        db.flush()
    interest_account = data.interest_account_id or system_account(
        db, "INTEREST_EXPENSE" if data.direction == "PAYABLE" else "INTEREST_INCOME").id
    loan = Loan(name=data.name, direction=data.direction, lender=data.lender, account_id=account.id,
                interest_account_id=interest_account, bank_account_id=data.bank_account_id,
                principal=money(data.principal), interest_rate=data.interest_rate, start_date=data.start_date,
                term_months=data.term_months, repayment_amount=data.repayment_amount,
                is_connected_party=data.is_connected_party, notes=data.notes)
    db.add(loan)
    db.flush()
    record(db, actor, "create", "loan", loan.id, f"Created loan {loan.name} ({loan.direction.lower()})")
    return loan


def record_transaction(db: Session, actor: Actor, loan_id: int, data) -> LoanTransaction:
    loan = db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    if loan.status != "ACTIVE":
        raise Conflict("This loan is settled")
    amount = money(data.amount)
    if amount <= 0:
        raise Invalid("The amount must be more than zero")
    interest = money(data.interest_portion or ZERO)
    if data.kind == "REPAYMENT" and interest > amount:
        raise Invalid("The interest portion cannot be more than the repayment")
    payable = loan.direction == "PAYABLE"
    bank = None
    if data.kind in ("DRAWDOWN", "REPAYMENT"):
        bank = db.get(BankAccount, data.bank_account_id or loan.bank_account_id or 0)
        if bank is None:
            raise Invalid("Choose the bank account the money went through")
    draft = posting.Draft()
    label = f"Loan {loan.name}: {data.kind.lower()}"
    if data.kind == "DRAWDOWN":
        # payable: money in (Dr bank, Cr loan); receivable: money out (Dr loan, Cr bank)
        draft.add(bank.account_id, amount if payable else -amount, description=label)
        draft.add(loan.account_id, -amount if payable else amount, description=label)
        principal = amount
    elif data.kind == "REPAYMENT":
        principal = amount - interest
        draft.add(bank.account_id, -amount if payable else amount, description=label)
        draft.add(loan.account_id, principal if payable else -principal, description=label)
        draft.add(loan.interest_account_id, interest if payable else -interest, description=f"{label} (interest)")
    elif data.kind in ("INTEREST", "FEE"):
        principal = ZERO
        interest = amount
        draft.add(loan.interest_account_id, amount if payable else -amount, description=label)
        draft.add(loan.account_id, -amount if payable else amount, description=label)
    else:
        raise Invalid("Kind must be DRAWDOWN, REPAYMENT, INTEREST or FEE")
    if data.kind == "REPAYMENT" and principal > balance(db, loan) + Decimal("0.005"):
        raise Invalid(f"The capital part ({principal}) is more than the balance owed ({balance(db, loan)})")
    txn_row = LoanTransaction(loan_id=loan.id, txn_date=data.txn_date, kind=data.kind, amount=amount,
                              interest_portion=interest, principal_portion=principal,
                              bank_account_id=bank.id if bank else None, reference=data.reference,
                              created_by_id=actor.user_id)
    db.add(txn_row)
    db.flush()
    txn = posting.post(db, actor, txn_date=data.txn_date, source_type="loan", source_id=txn_row.id,
                       description=label, lines=draft.lines, reference=data.reference or loan.name[:60])
    txn_row.gl_transaction_id = txn.id
    if balance(db, loan) == 0 and data.kind == "REPAYMENT":
        loan.status = "SETTLED"
    record(db, actor, "post", "loan_transaction", txn_row.id, f"{label} {amount}")
    return txn_row


def suggested_interest(db: Session, loan: Loan, start: date, end: date) -> Decimal:
    """Simple daily interest on the ledger balance (365-day year) for [start, end]."""
    total = ZERO
    day = start
    while day <= end:
        total += balance(db, loan, day) * loan.interest_rate / Decimal(100) / Decimal(365)
        day += timedelta(days=1)
    return money(total)


def current_portion(db: Session, loan: Loan, as_at: date) -> Decimal:
    """Capital falling due within 12 months (for presenting part of the loan as a current liability)."""
    owed = balance(db, loan, as_at)
    if owed <= 0:
        return ZERO
    remaining_months = max(loan.term_months - _elapsed_months(loan.start_date, as_at), 1)
    rows = schedule(owed, loan.interest_rate, remaining_months, as_at, loan.repayment_amount)
    return min(sum((r["capital"] for r in rows[:12]), ZERO), owed)


def _elapsed_months(start: date, as_at: date) -> int:
    return max((as_at.year - start.year) * 12 + as_at.month - start.month, 0)
