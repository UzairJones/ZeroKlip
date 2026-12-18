"""Bank accounts, statement import and matching, bank rules, reconciliation."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import (
    Account,
    BankAccount,
    BankRule,
    GLLine,
    GLTransaction,
    Reconciliation,
    ReconciliationItem,
    StatementImport,
    StatementLine,
)
from zeroklip.money import ZERO, money
from zeroklip.sa import validators as v
from zeroklip.services import cashbook, statements
from zeroklip.services.audit import Actor, record

# ---------------------------------------------------------------- bank accounts


def create_bank_account(db: Session, actor: Actor, data) -> BankAccount:
    if data.branch_code and v.branch_code_problem(data.branch_code):
        raise Invalid(v.branch_code_problem(data.branch_code))
    if data.account_number and v.bank_account_problem(data.account_number):
        raise Invalid(v.bank_account_problem(data.account_number))
    if data.account_id:
        account = db.get(Account, data.account_id)
        if account is None or account.sub_type not in ("BANK", "CREDIT_CARD"):
            raise Invalid("Link a ledger account of category BANK or CREDIT_CARD")
        if db.execute(select(BankAccount.id).where(BankAccount.account_id == account.id)).first():
            raise Conflict("That ledger account already belongs to a bank account")
    else:
        is_card = data.account_type == "CREDIT_CARD"
        first, last = (2061, 2099) if is_card else (1001, 1049)
        codes = set(db.execute(select(Account.code)).scalars())
        code = next((str(n) for n in range(first, last + 1) if str(n) not in codes), None)
        if code is None:
            raise Conflict("No free ledger code for a new bank account; create the ledger account first")
        account = Account(code=code, name=f"Bank - {data.name}" if not is_card else data.name,
                          account_type="LIABILITY" if is_card else "ASSET",
                          sub_type="CREDIT_CARD" if is_card else "BANK")
        db.add(account)
        db.flush()
    bank = BankAccount(name=data.name, account_id=account.id, bank_name=data.bank_name,
                       branch_code=data.branch_code, account_number=data.account_number,
                       account_type=data.account_type)
    db.add(bank)
    db.flush()
    record(db, actor, "create", "bank_account", bank.id, f"Created bank account {bank.name}")
    return bank


def update_bank_account(db: Session, actor: Actor, bank_id: int, data) -> BankAccount:
    bank = db.get(BankAccount, bank_id)
    if bank is None:
        raise NotFound("Bank account not found")
    values = data.model_dump(exclude_unset=True)
    if values.get("branch_code") and v.branch_code_problem(values["branch_code"]):
        raise Invalid(v.branch_code_problem(values["branch_code"]))
    if values.get("account_number"):
        if "•" in values["account_number"]:
            values.pop("account_number")
        elif v.bank_account_problem(values["account_number"]):
            raise Invalid(v.bank_account_problem(values["account_number"]))
    for key, value in values.items():
        setattr(bank, key, value)
    record(db, actor, "update", "bank_account", bank.id, f"Updated bank account {bank.name}",
           {"changed": sorted(values)})
    return bank


def gl_balance(db: Session, bank: BankAccount, as_at: date | None = None) -> Decimal:
    from zeroklip.services.balances import balance

    return balance(db, bank.account_id, as_at=as_at)


# ---------------------------------------------------------------- statements


def import_statement(db: Session, actor: Actor, bank_id: int, filename: str, content: bytes, file_format: str,
                     mapping: dict | None = None) -> StatementImport:
    bank = db.get(BankAccount, bank_id)
    if bank is None:
        raise NotFound("Bank account not found")
    try:
        if file_format == "csv":
            parsed = statements.parse_csv(content, mapping)
        elif file_format == "ofx":
            parsed = statements.parse_ofx(content)
        elif file_format == "qif":
            parsed = statements.parse_qif(content, (mapping or {}).get("date_format"))
        else:
            raise Invalid("Supported formats: csv, ofx, qif")
    except statements.StatementError as exc:
        raise Invalid(str(exc)) from None
    batch = StatementImport(bank_account_id=bank.id, filename=filename[:200], file_format=file_format,
                            imported_by_id=actor.user_id)
    db.add(batch)
    db.flush()
    existing = set(db.execute(select(StatementLine.fingerprint).where(StatementLine.bank_account_id == bank.id)).scalars())
    added = duplicates = 0
    for line, fingerprint in zip(parsed, statements.fingerprints(parsed)):
        if fingerprint in existing:
            duplicates += 1
            continue
        existing.add(fingerprint)
        db.add(StatementLine(bank_account_id=bank.id, import_id=batch.id, line_date=line.line_date,
                             description=line.description, reference=line.reference, amount=line.amount,
                             balance=line.balance, fingerprint=fingerprint))
        added += 1
    batch.line_count, batch.duplicate_count = added, duplicates
    db.flush()
    record(db, actor, "import", "bank_statement", batch.id,
           f"Imported {added} statement lines into {bank.name} ({duplicates} duplicates skipped)")
    return batch


def gl_amount(line: GLLine) -> Decimal:
    return line.debit - line.credit


def matched_gl_ids(db: Session, bank: BankAccount) -> set[int]:
    return set(db.execute(select(StatementLine.matched_gl_line_id).where(
        StatementLine.bank_account_id == bank.id, StatementLine.matched_gl_line_id.is_not(None))).scalars())


def candidates(db: Session, line: StatementLine, window_days: int = 10) -> list[GLLine]:
    bank = db.get(BankAccount, line.bank_account_id)
    taken = matched_gl_ids(db, bank)
    column = GLLine.debit if line.amount > 0 else GLLine.credit
    rows = db.execute(
        select(GLLine).join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
        .where(GLLine.account_id == bank.account_id, column == abs(line.amount),
               GLTransaction.txn_date.between(line.line_date - timedelta(days=window_days),
                                              line.line_date + timedelta(days=window_days)))
    ).scalars().all()
    rows = [r for r in rows if r.id not in taken]
    rows.sort(key=lambda r: abs((r.transaction.txn_date - line.line_date).days))
    return rows


def match(db: Session, actor: Actor, line_id: int, gl_line_id: int) -> StatementLine:
    line = db.get(StatementLine, line_id)
    gl_line = db.get(GLLine, gl_line_id)
    if line is None or gl_line is None:
        raise NotFound("Statement line or ledger line not found")
    bank = db.get(BankAccount, line.bank_account_id)
    if gl_line.account_id != bank.account_id:
        raise Invalid("That ledger line is not on this bank account")
    if gl_amount(gl_line) != line.amount:
        raise Invalid(f"Amounts differ: statement {line.amount}, ledger {gl_amount(gl_line)}")
    if line.status == "MATCHED":
        raise Conflict("This statement line is already matched")
    if gl_line.id in matched_gl_ids(db, bank):
        raise Conflict("That ledger line is already matched to another statement line")
    line.status = "MATCHED"
    line.matched_gl_line_id = gl_line.id
    line.matched_by_id = actor.user_id
    line.matched_at = utcnow()
    record(db, actor, "match", "statement_line", line.id, f"Matched statement line to ledger line {gl_line.id}")
    return line


def unmatch(db: Session, actor: Actor, line_id: int) -> StatementLine:
    line = db.get(StatementLine, line_id)
    if line is None:
        raise NotFound("Statement line not found")
    if line.matched_gl_line_id:
        done = db.execute(select(ReconciliationItem).join(Reconciliation).where(
            ReconciliationItem.gl_line_id == line.matched_gl_line_id, Reconciliation.status == "COMPLETED")).first()
        if done:
            raise Conflict("The matched ledger line is in a completed reconciliation")
    line.status = "UNMATCHED"
    line.matched_gl_line_id = None
    record(db, actor, "unmatch", "statement_line", line.id, "Unmatched statement line")
    return line


def ignore(db: Session, actor: Actor, line_id: int, ignored: bool = True) -> StatementLine:
    line = db.get(StatementLine, line_id)
    if line is None:
        raise NotFound("Statement line not found")
    if line.status == "MATCHED":
        raise Conflict("Unmatch the line first")
    line.status = "IGNORED" if ignored else "UNMATCHED"
    record(db, actor, "ignore" if ignored else "restore", "statement_line", line.id,
           "Ignored statement line (e.g. already captured elsewhere)" if ignored else "Restored statement line")
    return line


def create_entry_from_line(db: Session, actor: Actor, line_id: int, *, account_id: int, tax_code_id: int | None,
                           description: str | None, payee: str | None = None,
                           cost_centre_id: int | None = None) -> StatementLine:
    line = db.get(StatementLine, line_id)
    if line is None:
        raise NotFound("Statement line not found")
    if line.status != "UNMATCHED":
        raise Conflict("Only unmatched lines can be booked")
    data = SimpleNamespace(
        kind="RECEIPT" if line.amount > 0 else "PAYMENT", bank_account_id=line.bank_account_id,
        entry_date=line.line_date, payee=payee or line.description[:200], reference=line.reference,
        description=description or line.description,
        lines=[SimpleNamespace(account_id=account_id, description=description or line.description,
                               amount=abs(line.amount), tax_code_id=tax_code_id, cost_centre_id=cost_centre_id)],
    )
    entry = cashbook.save(db, actor, data)
    entry = cashbook.post(db, actor, entry.id)
    bank = db.get(BankAccount, line.bank_account_id)
    gl_line = next(l for l in db.get(GLTransaction, entry.gl_transaction_id).lines if l.account_id == bank.account_id)
    return match(db, actor, line.id, gl_line.id)


def rule_for(rules: list[BankRule], line: StatementLine) -> BankRule | None:
    text = f"{line.description} {line.reference or ''}".lower()
    for rule in rules:
        if rule.bank_account_id and rule.bank_account_id != line.bank_account_id:
            continue
        if rule.direction == "IN" and line.amount <= 0 or rule.direction == "OUT" and line.amount >= 0:
            continue
        if rule.match_text.lower() in text:
            return rule
    return None


def active_rules(db: Session) -> list[BankRule]:
    return db.execute(select(BankRule).where(BankRule.is_active.is_(True))
                      .order_by(BankRule.priority, BankRule.id)).scalars().all()


def apply_rules(db: Session, actor: Actor, bank_id: int) -> dict:
    rules = active_rules(db)
    booked = 0
    for line in db.execute(select(StatementLine).where(StatementLine.bank_account_id == bank_id,
                                                       StatementLine.status == "UNMATCHED")
                           .order_by(StatementLine.line_date)).scalars().all():
        rule = rule_for(rules, line)
        if rule is None:
            continue
        create_entry_from_line(db, actor, line.id, account_id=rule.account_id, tax_code_id=rule.tax_code_id,
                               description=line.description, payee=rule.payee)
        booked += 1
    return {"booked": booked}


def auto_match(db: Session, actor: Actor, bank_id: int) -> dict:
    """Match lines that have exactly one ledger line with the same amount within 10 days."""
    matched = 0
    for line in db.execute(select(StatementLine).where(StatementLine.bank_account_id == bank_id,
                                                       StatementLine.status == "UNMATCHED")).scalars().all():
        found = candidates(db, line)
        if len(found) == 1:
            match(db, actor, line.id, found[0].id)
            matched += 1
    return {"matched": matched}


# ---------------------------------------------------------------- reconciliation


def _completed(db: Session, bank_id: int) -> list[Reconciliation]:
    return db.execute(select(Reconciliation).where(Reconciliation.bank_account_id == bank_id,
                                                   Reconciliation.status == "COMPLETED")
                      .order_by(Reconciliation.statement_date.desc(), Reconciliation.id.desc())).scalars().all()


def start_reconciliation(db: Session, actor: Actor, bank_id: int, statement_date: date,
                         statement_balance: Decimal) -> Reconciliation:
    bank = db.get(BankAccount, bank_id)
    if bank is None:
        raise NotFound("Bank account not found")
    if db.execute(select(Reconciliation.id).where(Reconciliation.bank_account_id == bank_id,
                                                  Reconciliation.status == "IN_PROGRESS")).first():
        raise Conflict("Finish or delete the reconciliation in progress first")
    previous = _completed(db, bank_id)
    if previous and statement_date < previous[0].statement_date:
        raise Invalid(f"The last reconciliation was at {previous[0].statement_date.isoformat()}; use a later date")
    rec = Reconciliation(bank_account_id=bank_id, statement_date=statement_date,
                         statement_balance=money(statement_balance),
                         opening_balance=previous[0].statement_balance if previous else ZERO,
                         created_by_id=actor.user_id)
    db.add(rec)
    db.flush()
    # Tick what was already matched to statement lines up to the statement date.
    for line in candidates_for_reconciliation(db, rec):
        if line["matched"]:
            db.add(ReconciliationItem(reconciliation_id=rec.id, gl_line_id=line["gl_line_id"]))
    db.flush()
    record(db, actor, "start", "reconciliation", rec.id,
           f"Started reconciliation of {bank.name} at {statement_date.isoformat()}")
    return rec


def candidates_for_reconciliation(db: Session, rec: Reconciliation) -> list[dict]:
    bank = db.get(BankAccount, rec.bank_account_id)
    done_ids = set(db.execute(select(ReconciliationItem.gl_line_id).join(Reconciliation).where(
        Reconciliation.bank_account_id == bank.id, Reconciliation.status == "COMPLETED")).scalars())
    ticked = set(db.execute(select(ReconciliationItem.gl_line_id).where(
        ReconciliationItem.reconciliation_id == rec.id)).scalars())
    matched = matched_gl_ids(db, bank)
    rows = db.execute(
        select(GLLine, GLTransaction).join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
        .where(GLLine.account_id == bank.account_id, GLTransaction.txn_date <= rec.statement_date)
        .order_by(GLTransaction.txn_date, GLLine.id)
    ).all()
    result = []
    for gl_line, txn in rows:
        if gl_line.id in done_ids:
            continue
        result.append({
            "gl_line_id": gl_line.id, "date": txn.txn_date, "reference": txn.reference,
            "description": gl_line.description or txn.description, "amount": gl_amount(gl_line),
            "ticked": gl_line.id in ticked, "matched": gl_line.id in matched,
        })
    return result


def summary(db: Session, rec: Reconciliation) -> dict:
    lines = candidates_for_reconciliation(db, rec)
    ticked_total = sum((l["amount"] for l in lines if l["ticked"]), ZERO)
    reconciled = rec.opening_balance + ticked_total
    bank = db.get(BankAccount, rec.bank_account_id)
    ledger = gl_balance(db, bank, rec.statement_date)
    outstanding_deposits = sum((l["amount"] for l in lines if not l["ticked"] and l["amount"] > 0), ZERO)
    outstanding_payments = sum((-l["amount"] for l in lines if not l["ticked"] and l["amount"] < 0), ZERO)
    return {
        "id": rec.id, "bank_account_id": rec.bank_account_id, "bank_name": bank.name,
        "statement_date": rec.statement_date, "statement_balance": rec.statement_balance,
        "opening_balance": rec.opening_balance, "ticked_total": ticked_total, "reconciled_balance": reconciled,
        "difference": rec.statement_balance - reconciled, "ledger_balance": ledger,
        "outstanding_deposits": outstanding_deposits, "outstanding_payments": outstanding_payments,
        "status": rec.status, "completed_at": rec.completed_at, "lines": lines,
    }


def toggle(db: Session, actor: Actor, rec_id: int, gl_line_ids: list[int], ticked: bool) -> Reconciliation:
    rec = db.get(Reconciliation, rec_id)
    if rec is None or rec.status != "IN_PROGRESS":
        raise Conflict("Only a reconciliation in progress can be changed")
    allowed = {l["gl_line_id"] for l in candidates_for_reconciliation(db, rec)}
    for gl_line_id in gl_line_ids:
        if gl_line_id not in allowed:
            raise Invalid(f"Ledger line {gl_line_id} cannot be part of this reconciliation")
        existing = db.execute(select(ReconciliationItem).where(ReconciliationItem.gl_line_id == gl_line_id)).scalar_one_or_none()
        if ticked and existing is None:
            db.add(ReconciliationItem(reconciliation_id=rec.id, gl_line_id=gl_line_id))
        elif not ticked and existing is not None and existing.reconciliation_id == rec.id:
            db.delete(existing)
    db.flush()
    return rec


def complete(db: Session, actor: Actor, rec_id: int) -> Reconciliation:
    rec = db.get(Reconciliation, rec_id)
    if rec is None or rec.status != "IN_PROGRESS":
        raise Conflict("Only a reconciliation in progress can be completed")
    info = summary(db, rec)
    if info["difference"] != 0:
        raise Invalid(f"The reconciliation is out by {info['difference']}; tick or capture the missing items")
    rec.status = "COMPLETED"
    rec.completed_by_id = actor.user_id
    rec.completed_at = utcnow()
    record(db, actor, "complete", "reconciliation", rec.id,
           f"Completed bank reconciliation at {rec.statement_date.isoformat()} (balance {rec.statement_balance})")
    return rec


def delete_reconciliation(db: Session, actor: Actor, rec_id: int) -> None:
    rec = db.get(Reconciliation, rec_id)
    if rec is None:
        raise NotFound("Reconciliation not found")
    if rec.status == "COMPLETED":
        latest = _completed(db, rec.bank_account_id)[0]
        if latest.id != rec.id:
            raise Conflict("Only the most recent completed reconciliation can be undone")
    for item in db.execute(select(ReconciliationItem).where(ReconciliationItem.reconciliation_id == rec.id)).scalars():
        db.delete(item)
    record(db, actor, "delete", "reconciliation", rec.id,
           f"Deleted {'completed ' if rec.status == 'COMPLETED' else ''}reconciliation at {rec.statement_date.isoformat()}")
    db.delete(rec)


def last_reconciled(db: Session, bank_id: int) -> Reconciliation | None:
    done = _completed(db, bank_id)
    return done[0] if done else None


def unmatched_count(db: Session, bank_id: int) -> int:
    return db.execute(select(func.count()).select_from(StatementLine).where(
        StatementLine.bank_account_id == bank_id, StatementLine.status == "UNMATCHED")).scalar_one()
