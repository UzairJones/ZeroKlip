"""Bank accounts, cashbook, transfers, statement import/matching, bank rules, reconciliation."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from zeroklip.api.common import Model, MoneyIn, PositiveMoney, csv_response
from zeroklip.api.deps import Ctx, require
from zeroklip.config import get_settings
from zeroklip.errors import Invalid, NotFound
from zeroklip.models import BankAccount, BankRule, CashbookEntry, Reconciliation, StatementLine
from zeroklip.models.banking import BANK_ACCOUNT_TYPES
from zeroklip.security.crypto import mask
from zeroklip.services import banking, cashbook, statements
from zeroklip.services.audit import record

router = APIRouter(prefix="/banking", tags=["banking"])

# ---------------------------------------------------------------- bank accounts


class BankIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    account_id: int | None = None
    bank_name: str | None = Field(default=None, max_length=60)
    branch_code: str | None = Field(default=None, max_length=10)
    account_number: str | None = Field(default=None, max_length=40)
    account_type: str = "CHEQUE"


class BankUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    bank_name: str | None = Field(default=None, max_length=60)
    branch_code: str | None = Field(default=None, max_length=10)
    account_number: str | None = Field(default=None, max_length=40)
    account_type: str | None = None
    is_active: bool | None = None


class BankOut(Model):
    id: int
    name: str
    account_id: int
    bank_name: str | None
    branch_code: str | None
    account_number: str | None
    account_type: str
    is_active: bool
    balance: Decimal | None = None
    last_reconciled: date | None = None
    unmatched_lines: int = 0


def bank_out(db, bank: BankAccount) -> BankOut:
    out = BankOut.model_validate(bank)
    out.account_number = mask(bank.account_number)
    out.balance = banking.gl_balance(db, bank)
    last = banking.last_reconciled(db, bank.id)
    out.last_reconciled = last.statement_date if last else None
    out.unmatched_lines = banking.unmatched_count(db, bank.id)
    return out


@router.get("/accounts", response_model=list[BankOut])
def list_banks(ctx: Ctx = Depends(require("banking:read")), include_inactive: bool = False):
    query = select(BankAccount).order_by(BankAccount.id)
    if not include_inactive:
        query = query.where(BankAccount.is_active.is_(True))
    return [bank_out(ctx.db, b) for b in ctx.db.execute(query).scalars()]


@router.get("/accounts/options")
def bank_options(ctx: Ctx = Depends(require(None))):
    """Names only, for pickers in other modules (payments, payroll)."""
    return [{"id": b.id, "name": b.name, "account_type": b.account_type} for b in
            ctx.db.execute(select(BankAccount).where(BankAccount.is_active.is_(True)).order_by(BankAccount.id)).scalars()]


@router.post("/accounts", response_model=BankOut, status_code=201)
def create_bank(body: BankIn, ctx: Ctx = Depends(require("ledger:admin"))):
    if body.account_type not in BANK_ACCOUNT_TYPES:
        raise Invalid(f"Account type must be one of {', '.join(BANK_ACCOUNT_TYPES)}")
    bank = banking.create_bank_account(ctx.db, ctx.actor, body)
    ctx.db.commit()
    return bank_out(ctx.db, bank)


@router.patch("/accounts/{bank_id}", response_model=BankOut)
def update_bank(bank_id: int, body: BankUpdate, ctx: Ctx = Depends(require("ledger:admin"))):
    if body.account_type and body.account_type not in BANK_ACCOUNT_TYPES:
        raise Invalid(f"Account type must be one of {', '.join(BANK_ACCOUNT_TYPES)}")
    bank = banking.update_bank_account(ctx.db, ctx.actor, bank_id, body)
    ctx.db.commit()
    return bank_out(ctx.db, bank)


@router.get("/accounts/{bank_id}/number")
def reveal_number(bank_id: int, ctx: Ctx = Depends(require("banking:post"))):
    bank = ctx.db.get(BankAccount, bank_id)
    if bank is None:
        raise NotFound("Bank account not found")
    record(ctx.db, ctx.actor, "reveal", "bank_account", bank.id, "Viewed bank account number")
    ctx.db.commit()
    return {"account_number": bank.account_number}


# ---------------------------------------------------------------- cashbook


class CashLineIn(BaseModel):
    account_id: int
    description: str | None = Field(default=None, max_length=300)
    amount: PositiveMoney
    tax_code_id: int | None = None
    cost_centre_id: int | None = None


class CashIn(BaseModel):
    kind: str = Field(pattern="^(RECEIPT|PAYMENT)$")
    bank_account_id: int
    entry_date: date
    payee: str | None = Field(default=None, max_length=200)
    reference: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    lines: list[CashLineIn] = Field(min_length=1, max_length=200)
    post: bool = False


class CashLineOut(Model):
    id: int
    line_no: int
    account_id: int
    description: str | None
    amount: Decimal
    tax_code_id: int | None
    tax_amount: Decimal
    net_amount: Decimal
    cost_centre_id: int | None


class CashOut(Model):
    id: int
    kind: str
    number: str | None
    status: str
    bank_account_id: int
    to_bank_account_id: int | None
    entry_date: date
    payee: str | None
    reference: str | None
    description: str | None
    total: Decimal
    gl_transaction_id: int | None
    created_by_id: int | None
    posted_at: datetime | None
    created_at: datetime
    lines: list[CashLineOut] = []


class TransferIn(BaseModel):
    from_bank_account_id: int
    to_bank_account_id: int
    amount: PositiveMoney
    transfer_date: date
    reference: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)


class ReverseIn(BaseModel):
    reversal_date: date
    reason: str = Field(min_length=5, max_length=200)


@router.get("/cashbook")
def list_cashbook(ctx: Ctx = Depends(require("banking:read")), bank_account_id: int | None = None,
                  kind: str | None = None, status: str | None = None, q: str | None = Query(default=None, max_length=100),
                  date_from: date | None = None, date_to: date | None = None,
                  limit: int = Query(default=100, le=1000), offset: int = 0):
    query = select(CashbookEntry)
    if bank_account_id:
        query = query.where(or_(CashbookEntry.bank_account_id == bank_account_id,
                                CashbookEntry.to_bank_account_id == bank_account_id))
    if kind:
        query = query.where(CashbookEntry.kind == kind)
    if status:
        query = query.where(CashbookEntry.status == status)
    if q:
        query = query.where(or_(CashbookEntry.payee.ilike(f"%{q}%"), CashbookEntry.description.ilike(f"%{q}%"),
                                CashbookEntry.number.ilike(f"%{q}%"), CashbookEntry.reference.ilike(f"%{q}%")))
    if date_from:
        query = query.where(CashbookEntry.entry_date >= date_from)
    if date_to:
        query = query.where(CashbookEntry.entry_date <= date_to)
    total = ctx.db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = ctx.db.execute(query.order_by(CashbookEntry.entry_date.desc(), CashbookEntry.id.desc())
                          .limit(limit).offset(offset)).scalars().all()
    return {"items": [CashOut.model_validate(r) for r in rows], "total": total}


@router.get("/cashbook/{entry_id}", response_model=CashOut)
def get_cash(entry_id: int, ctx: Ctx = Depends(require("banking:read"))):
    entry = ctx.db.get(CashbookEntry, entry_id)
    if entry is None:
        raise NotFound("Cashbook entry not found")
    return entry


@router.post("/cashbook", response_model=CashOut, status_code=201)
def create_cash(body: CashIn, ctx: Ctx = Depends(require("banking:write"))):
    entry = cashbook.save(ctx.db, ctx.actor, body)
    if body.post:
        if not ctx.can("banking:post"):
            raise Invalid("Save as a draft; someone with posting rights must post it")
        entry = cashbook.post(ctx.db, ctx.actor, entry.id)
    ctx.db.commit()
    return entry


@router.put("/cashbook/{entry_id}", response_model=CashOut)
def update_cash(entry_id: int, body: CashIn, ctx: Ctx = Depends(require("banking:write"))):
    entry = cashbook.save(ctx.db, ctx.actor, body, entry_id)
    ctx.db.commit()
    return entry


@router.post("/cashbook/{entry_id}/post", response_model=CashOut)
def post_cash(entry_id: int, ctx: Ctx = Depends(require("banking:post"))):
    entry = cashbook.post(ctx.db, ctx.actor, entry_id)
    ctx.db.commit()
    return entry


@router.post("/cashbook/{entry_id}/reverse", response_model=CashOut)
def reverse_cash(entry_id: int, body: ReverseIn, ctx: Ctx = Depends(require("banking:post"))):
    entry = cashbook.reverse(ctx.db, ctx.actor, entry_id, body.reversal_date, body.reason)
    ctx.db.commit()
    return entry


@router.delete("/cashbook/{entry_id}", status_code=204)
def delete_cash(entry_id: int, ctx: Ctx = Depends(require("banking:write"))):
    cashbook.delete(ctx.db, ctx.actor, entry_id)
    ctx.db.commit()


@router.post("/transfers", response_model=CashOut, status_code=201)
def transfer(body: TransferIn, ctx: Ctx = Depends(require("banking:post"))):
    entry = cashbook.transfer(ctx.db, ctx.actor, from_bank_id=body.from_bank_account_id,
                              to_bank_id=body.to_bank_account_id, amount=body.amount, on=body.transfer_date,
                              reference=body.reference, description=body.description)
    ctx.db.commit()
    return entry


# ---------------------------------------------------------------- statements


class LineOut(Model):
    id: int
    bank_account_id: int
    line_date: date
    description: str
    reference: str | None
    amount: Decimal
    balance: Decimal | None
    status: str
    matched_gl_line_id: int | None
    suggestion: dict | None = None


class MatchIn(BaseModel):
    gl_line_id: int


class BookIn(BaseModel):
    account_id: int
    tax_code_id: int | None = None
    description: str | None = Field(default=None, max_length=300)
    payee: str | None = Field(default=None, max_length=200)
    cost_centre_id: int | None = None


async def _read_body(request: Request) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise Invalid(f"Files can be at most {get_settings().max_upload_mb} MB")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/statements/preview")
async def preview_statement(request: Request, ctx: Ctx = Depends(require("banking:write"))):
    content = await _read_body(request)
    try:
        return statements.preview_csv(content)
    except statements.StatementError as exc:
        raise Invalid(str(exc)) from None


@router.post("/statements/import")
async def import_statement(request: Request, bank_account_id: int, file_format: str = Query(pattern="^(csv|ofx|qif)$"),
                           filename: str = Query(default="statement", max_length=200),
                           mapping: str | None = Query(default=None, max_length=2000),
                           ctx: Ctx = Depends(require("banking:write"))):
    content = await _read_body(request)
    parsed_mapping = None
    if mapping:
        try:
            parsed_mapping = json.loads(mapping)
            if not isinstance(parsed_mapping, dict):
                raise ValueError
        except ValueError:
            raise Invalid("The column mapping is not valid JSON") from None
    batch = banking.import_statement(ctx.db, ctx.actor, bank_account_id, filename, content, file_format, parsed_mapping)
    ctx.db.commit()
    return {"id": batch.id, "lines": batch.line_count, "duplicates": batch.duplicate_count}


@router.get("/statements/lines", response_model=list[LineOut])
def statement_lines(bank_account_id: int, ctx: Ctx = Depends(require("banking:read")), status: str | None = None,
                    limit: int = Query(default=500, le=5000)):
    query = select(StatementLine).where(StatementLine.bank_account_id == bank_account_id)
    if status:
        query = query.where(StatementLine.status == status)
    rows = ctx.db.execute(query.order_by(StatementLine.line_date.desc(), StatementLine.id.desc()).limit(limit)).scalars().all()
    rules = banking.active_rules(ctx.db)
    result = []
    for line in rows:
        out = LineOut.model_validate(line)
        if line.status == "UNMATCHED":
            found = banking.candidates(ctx.db, line)
            rule = banking.rule_for(rules, line)
            if found:
                txn = found[0].transaction
                out.suggestion = {"type": "match", "gl_line_id": found[0].id, "date": txn.txn_date.isoformat(),
                                  "reference": txn.reference, "description": found[0].description or txn.description,
                                  "count": len(found)}
            elif rule:
                out.suggestion = {"type": "rule", "rule_id": rule.id, "rule": rule.name, "account_id": rule.account_id,
                                  "tax_code_id": rule.tax_code_id}
        result.append(out)
    return result


@router.get("/statements/lines/{line_id}/candidates")
def line_candidates(line_id: int, ctx: Ctx = Depends(require("banking:read"))):
    line = ctx.db.get(StatementLine, line_id)
    if line is None:
        raise NotFound("Statement line not found")
    return [{"gl_line_id": c.id, "date": c.transaction.txn_date, "reference": c.transaction.reference,
             "description": c.description or c.transaction.description, "amount": c.debit - c.credit}
            for c in banking.candidates(ctx.db, line, window_days=31)]


@router.post("/statements/lines/{line_id}/match", response_model=LineOut)
def match_line(line_id: int, body: MatchIn, ctx: Ctx = Depends(require("banking:reconcile"))):
    line = banking.match(ctx.db, ctx.actor, line_id, body.gl_line_id)
    ctx.db.commit()
    return line


@router.post("/statements/lines/{line_id}/unmatch", response_model=LineOut)
def unmatch_line(line_id: int, ctx: Ctx = Depends(require("banking:reconcile"))):
    line = banking.unmatch(ctx.db, ctx.actor, line_id)
    ctx.db.commit()
    return line


@router.post("/statements/lines/{line_id}/ignore", response_model=LineOut)
def ignore_line(line_id: int, ctx: Ctx = Depends(require("banking:reconcile")), restore: bool = False):
    line = banking.ignore(ctx.db, ctx.actor, line_id, not restore)
    ctx.db.commit()
    return line


@router.post("/statements/lines/{line_id}/book", response_model=LineOut)
def book_line(line_id: int, body: BookIn, ctx: Ctx = Depends(require("banking:post"))):
    line = banking.create_entry_from_line(ctx.db, ctx.actor, line_id, account_id=body.account_id,
                                          tax_code_id=body.tax_code_id, description=body.description,
                                          payee=body.payee, cost_centre_id=body.cost_centre_id)
    ctx.db.commit()
    return line


@router.post("/statements/apply-rules")
def apply_rules(bank_account_id: int, ctx: Ctx = Depends(require("banking:post"))):
    result = banking.apply_rules(ctx.db, ctx.actor, bank_account_id)
    ctx.db.commit()
    return result


@router.post("/statements/auto-match")
def auto_match(bank_account_id: int, ctx: Ctx = Depends(require("banking:reconcile"))):
    result = banking.auto_match(ctx.db, ctx.actor, bank_account_id)
    ctx.db.commit()
    return result


# ---------------------------------------------------------------- rules


class RuleIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    match_text: str = Field(min_length=2, max_length=120)
    direction: str = Field(default="ANY", pattern="^(ANY|IN|OUT)$")
    bank_account_id: int | None = None
    account_id: int
    tax_code_id: int | None = None
    payee: str | None = Field(default=None, max_length=200)
    priority: int = Field(default=100, ge=0, le=10000)
    is_active: bool = True


class RuleOut(RuleIn, Model):
    id: int


@router.get("/rules", response_model=list[RuleOut])
def list_rules(ctx: Ctx = Depends(require("banking:read"))):
    return ctx.db.execute(select(BankRule).order_by(BankRule.priority, BankRule.id)).scalars().all()


@router.post("/rules", response_model=RuleOut, status_code=201)
def create_rule(body: RuleIn, ctx: Ctx = Depends(require("banking:write"))):
    rule = BankRule(**body.model_dump())
    ctx.db.add(rule)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "bank_rule", rule.id, f"Created bank rule {rule.name}")
    ctx.db.commit()
    return rule


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, body: RuleIn, ctx: Ctx = Depends(require("banking:write"))):
    rule = ctx.db.get(BankRule, rule_id)
    if rule is None:
        raise NotFound("Rule not found")
    for key, value in body.model_dump().items():
        setattr(rule, key, value)
    record(ctx.db, ctx.actor, "update", "bank_rule", rule.id, f"Updated bank rule {rule.name}")
    ctx.db.commit()
    return rule


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, ctx: Ctx = Depends(require("banking:write"))):
    rule = ctx.db.get(BankRule, rule_id)
    if rule is None:
        raise NotFound("Rule not found")
    record(ctx.db, ctx.actor, "delete", "bank_rule", rule.id, f"Deleted bank rule {rule.name}")
    ctx.db.delete(rule)
    ctx.db.commit()


# ---------------------------------------------------------------- reconciliation


class RecStart(BaseModel):
    bank_account_id: int
    statement_date: date
    statement_balance: MoneyIn


class ToggleIn(BaseModel):
    gl_line_ids: list[int] = Field(min_length=1, max_length=5000)
    ticked: bool


@router.get("/reconciliations")
def list_reconciliations(ctx: Ctx = Depends(require("banking:read")), bank_account_id: int | None = None):
    query = select(Reconciliation)
    if bank_account_id:
        query = query.where(Reconciliation.bank_account_id == bank_account_id)
    return [{"id": r.id, "bank_account_id": r.bank_account_id, "statement_date": r.statement_date,
             "statement_balance": r.statement_balance, "status": r.status, "completed_at": r.completed_at}
            for r in ctx.db.execute(query.order_by(Reconciliation.statement_date.desc(), Reconciliation.id.desc())).scalars()]


@router.post("/reconciliations", status_code=201)
def start_reconciliation(body: RecStart, ctx: Ctx = Depends(require("banking:reconcile"))):
    rec = banking.start_reconciliation(ctx.db, ctx.actor, body.bank_account_id, body.statement_date,
                                       body.statement_balance)
    ctx.db.commit()
    return banking.summary(ctx.db, rec)


@router.get("/reconciliations/{rec_id}")
def get_reconciliation(rec_id: int, ctx: Ctx = Depends(require("banking:read")),
                       format: str | None = Query(default=None, pattern="^(csv)$")):
    rec = ctx.db.get(Reconciliation, rec_id)
    if rec is None:
        raise NotFound("Reconciliation not found")
    result = banking.summary(ctx.db, rec)
    if format == "csv":
        rows = [["Statement balance", "", "", result["statement_balance"], ""],
                ["Reconciled balance", "", "", result["reconciled_balance"], ""],
                ["Difference", "", "", result["difference"], ""],
                ["Ledger balance", "", "", result["ledger_balance"], ""]]
        rows += [[l["date"], l["reference"], l["description"], l["amount"], "yes" if l["ticked"] else "outstanding"]
                 for l in result["lines"]]
        return csv_response(f"reconciliation-{rec.id}.csv", ["date", "reference", "description", "amount", "ticked"], rows)
    return result


@router.post("/reconciliations/{rec_id}/toggle")
def toggle(rec_id: int, body: ToggleIn, ctx: Ctx = Depends(require("banking:reconcile"))):
    rec = banking.toggle(ctx.db, ctx.actor, rec_id, body.gl_line_ids, body.ticked)
    ctx.db.commit()
    return banking.summary(ctx.db, rec)


@router.post("/reconciliations/{rec_id}/complete")
def complete(rec_id: int, ctx: Ctx = Depends(require("banking:reconcile"))):
    rec = banking.complete(ctx.db, ctx.actor, rec_id)
    ctx.db.commit()
    return banking.summary(ctx.db, rec)


@router.delete("/reconciliations/{rec_id}", status_code=204)
def delete_reconciliation(rec_id: int, ctx: Ctx = Depends(require("banking:reconcile"))):
    rec = ctx.db.get(Reconciliation, rec_id)
    if rec is not None and rec.status == "COMPLETED" and not ctx.can("ledger:admin"):
        raise Invalid("Only an accountant or administrator can undo a completed reconciliation")
    banking.delete_reconciliation(ctx.db, ctx.actor, rec_id)
    ctx.db.commit()
