"""VAT201 returns from the VAT entries the posting engine records.

Field rules (SARS GEN-ELEC-04-G01):
  - fields 1 / 1A / 10 hold VAT-inclusive consideration; 4 / 4A / 11 the VAT in it;
  - fields 2, 2A and 3 hold the value of zero-rated, exported and exempt supplies;
  - fields 12 and 14-18 hold VAT amounts;
  - credit notes issued -> field 18, credit notes received -> field 12 ("SARS" mode),
    or netted against the original fields ("NET" mode, a company setting);
  - bad debts written off -> field 17 (invoice basis).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, type_coerce
from sqlalchemy.orm import Session

from zeroklip.db.types import Money, utcnow
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Document, GLLine, GLTransaction, TaxCode, VatEntry, VatReturn
from zeroklip.money import ZERO, money
from zeroklip.sa.tax_tables import VAT_STANDARD_RATE
from zeroklip.sa.vat import FIELD_LABELS, VAT201_FIELDS, efiling_due_date, period_containing
from zeroklip.services import periods, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import extra_holidays, get_company, system_account

CONSIDERATION_TAX = {"1": "4", "1A": "4A", "10": "11"}


def map_entry(entry: VatEntry, code: TaxCode, mode: str) -> list[tuple[str, Decimal]]:
    """Which VAT201 fields one entry adds to, and by how much."""
    base, tax, kind = entry.base_amount, entry.tax_amount, entry.kind
    if kind == "bad_debt":
        return [("17", tax)]
    field = code.vat201_field
    if code.direction == "OUTPUT":
        credit = kind == "sale_credit"
        if code.tax_only:
            return [(field or "12", -tax if credit else tax)]
        if credit and mode == "SARS":
            return [("18", tax)] if tax else []
        sign = Decimal(-1) if credit else Decimal(1)
        if field in CONSIDERATION_TAX:
            return [(field, sign * (base + tax)), (CONSIDERATION_TAX[field], sign * tax)]
        if field in ("2", "2A", "3"):
            return [(field, sign * base)]
        if field == "12":
            return [("12", sign * tax)]
        return []
    if not code.claimable or field is None:
        return []
    credit = kind == "purchase_credit"
    if code.tax_only:
        return [(field, -tax if credit else tax)]
    if credit and mode == "SARS":
        return [("12", tax)] if tax else []
    return [(field, -tax if credit else tax)]


def compute(db: Session, start: date, end: date) -> dict:
    company = get_company(db)
    mode = company.vat_credit_note_mode or "SARS"
    fields: dict[str, Decimal] = {f: ZERO for f, _, _ in VAT201_FIELDS}
    detail = []
    rows = db.execute(
        select(VatEntry, TaxCode, GLTransaction)
        .join(TaxCode, TaxCode.id == VatEntry.tax_code_id)
        .join(GLTransaction, GLTransaction.id == VatEntry.transaction_id)
        .where(VatEntry.entry_date >= start, VatEntry.entry_date <= end)
        .order_by(VatEntry.entry_date, VatEntry.id)
    ).all()
    for entry, code, txn in rows:
        mapped = map_entry(entry, code, mode)
        for field, amount in mapped:
            fields[field] += amount
        detail.append({
            "date": entry.entry_date, "reference": entry.reference, "transaction_id": entry.transaction_id,
            "source_type": txn.source_type, "tax_code": code.code, "kind": entry.kind,
            "base": entry.base_amount, "tax": entry.tax_amount,
            "fields": ", ".join(f"{f}: {a}" for f, a in mapped) or "-",
        })
    fields["13"] = fields["4"] + fields["4A"] + fields["9"] + fields["11"] + fields["12"]
    fields["19"] = fields["14"] + fields["14A"] + fields["15"] + fields["15A"] + fields["16"] + fields["17"] + fields["18"]
    fields["20"] = fields["13"] - fields["19"]
    fields = {k: money(v) for k, v in fields.items()}

    # Reconciliation to the VAT accounts (excluding VAT transfer journals).
    output_acc = system_account(db, "VAT_OUTPUT").id
    input_acc = system_account(db, "VAT_INPUT").id
    movement = dict(db.execute(
        select(GLLine.account_id, type_coerce(func.sum(GLLine.credit) - func.sum(GLLine.debit), Money()))
        .join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
        .where(GLLine.account_id.in_([output_acc, input_acc]), GLTransaction.txn_date >= start,
               GLTransaction.txn_date <= end, GLTransaction.source_type != "vat_transfer")
        .group_by(GLLine.account_id)).all())
    ledger_net = money((movement.get(output_acc) or 0) + (movement.get(input_acc) or 0))
    warnings = []
    rate = VAT_STANDARD_RATE
    expected4 = money(fields["1"] * rate / (100 + rate))
    if abs(expected4 - fields["4"]) > Decimal("1.00"):
        warnings.append(f"Field 4 ({fields['4']}) differs from field 1 x 15/115 ({expected4}) by more than R1 "
                        "- check documents with mixed rates.")
    if ledger_net != fields["20"]:
        warnings.append(f"The VAT accounts moved {ledger_net} in this period but field 20 is {fields['20']}. "
                        "Look for journals posted straight to VAT accounts without a VAT code.")
    no_invoice = db.execute(select(Document).where(
        Document.doc_type == "SUPPLIER_INVOICE", Document.status == "POSTED", Document.valid_tax_invoice.is_(False),
        Document.doc_date >= start, Document.doc_date <= end, Document.base_tax > 0)).scalars().all()
    for doc in no_invoice:
        warnings.append(f"Input VAT on supplier invoice {doc.number} ({doc.reference}) is claimed but no valid tax "
                        "invoice is on file - SARS only allows the claim once you hold one.")
    big_abridged = db.execute(select(Document).where(
        Document.doc_type == "SUPPLIER_INVOICE", Document.status == "POSTED", Document.base_total > 5000,
        Document.doc_date >= start, Document.doc_date <= end, Document.base_tax > 0,
        (Document.party_vat_number.is_(None)) | (Document.party_vat_number == ""))).scalars().all()
    for doc in big_abridged:
        warnings.append(f"Supplier invoice {doc.number} is over R5 000 with VAT, but the supplier has no VAT number "
                        "on record - a full tax invoice must show the supplier's VAT number.")
    holidays = extra_holidays(company)
    return {
        "period_start": start, "period_end": end, "mode": mode,
        "fields": [{"field": f, "label": FIELD_LABELS[f], "section": s, "amount": fields[f]} for f, _, s in VAT201_FIELDS],
        "values": fields, "ledger_net": ledger_net, "warnings": warnings, "detail": detail,
        "due_date": efiling_due_date(end, holidays),
    }


def current_period(db: Session, on: date | None = None) -> tuple[date, date]:
    company = get_company(db)
    return period_containing(on or date.today(), company.vat_category, company.financial_year_end_month)


def prepare(db: Session, actor: Actor, start: date, end: date) -> VatReturn:
    company = get_company(db)
    if not company.vat_registered:
        raise Invalid("The company is not registered for VAT")
    expected = period_containing(start, company.vat_category, company.financial_year_end_month)
    if (start, end) != expected:
        raise Invalid(f"For VAT category {company.vat_category} the period containing {start.isoformat()} is "
                      f"{expected[0].isoformat()} to {expected[1].isoformat()}")
    existing = db.execute(select(VatReturn).where(VatReturn.period_start == start, VatReturn.period_end == end)).scalar_one_or_none()
    if existing and existing.status == "SUBMITTED":
        raise Conflict("This VAT return has been submitted")
    result = compute(db, start, end)
    snapshot = {item["field"]: str(item["amount"]) for item in result["fields"]}
    vat_return = existing or VatReturn(period_start=start, period_end=end)
    vat_return.fields = snapshot
    if existing is None:
        db.add(vat_return)
    db.flush()
    record(db, actor, "prepare", "vat_return", vat_return.id,
           f"Prepared VAT201 {start.isoformat()} - {end.isoformat()}: field 20 = {snapshot['20']}")
    return vat_return


def submit(db: Session, actor: Actor, return_id: int, sars_reference: str | None, transfer_date: date | None) -> VatReturn:
    """Mark as submitted on eFiling: snapshot, lock VAT-bearing postings, move balances to VAT control."""
    vat_return = db.get(VatReturn, return_id)
    if vat_return is None:
        raise NotFound("VAT return not found")
    if vat_return.status == "SUBMITTED":
        raise Conflict("Already submitted")
    earlier = db.execute(select(VatReturn).where(VatReturn.period_end < vat_return.period_start,
                                                 VatReturn.status != "SUBMITTED")).scalars().first()
    if earlier:
        raise Conflict(f"Submit the earlier return ({earlier.period_start} - {earlier.period_end}) first")
    result = compute(db, vat_return.period_start, vat_return.period_end)
    vat_return.fields = {item["field"]: str(item["amount"]) for item in result["fields"]}
    output_acc = system_account(db, "VAT_OUTPUT").id
    input_acc = system_account(db, "VAT_INPUT").id
    control = system_account(db, "VAT_CONTROL").id
    rows = dict(db.execute(
        select(GLLine.account_id, type_coerce(func.sum(GLLine.debit) - func.sum(GLLine.credit), Money()))
        .join(GLTransaction, GLTransaction.id == GLLine.transaction_id)
        .where(GLLine.account_id.in_([output_acc, input_acc]),
               GLTransaction.txn_date >= vat_return.period_start, GLTransaction.txn_date <= vat_return.period_end,
               GLTransaction.source_type != "vat_transfer")
        .group_by(GLLine.account_id)).all())
    draft = posting.Draft()
    out_balance = money(rows.get(output_acc) or 0)  # debit-positive (normally negative)
    in_balance = money(rows.get(input_acc) or 0)
    draft.add(output_acc, -out_balance, description="VAT output transferred to VAT control")
    draft.add(input_acc, -in_balance, description="VAT input transferred to VAT control")
    draft.add(control, out_balance + in_balance, description="VAT payable/(refundable) per VAT201")
    on = transfer_date or vat_return.period_end
    if draft.lines:
        txn = posting.post(db, actor, txn_date=on, source_type="vat_transfer", source_id=vat_return.id,
                           description=f"VAT201 {vat_return.period_start.isoformat()} - {vat_return.period_end.isoformat()}",
                           lines=draft.lines, reference=sars_reference or "VAT201")
        vat_return.gl_transaction_id = txn.id
    vat_return.status = "SUBMITTED"
    vat_return.submitted_at = utcnow()
    vat_return.submitted_by_id = actor.user_id
    vat_return.sars_reference = sars_reference
    company = get_company(db)
    if company.vat_lock_date is None or company.vat_lock_date < vat_return.period_end:
        company.vat_lock_date = vat_return.period_end
    record(db, actor, "submit", "vat_return", vat_return.id,
           f"Marked VAT201 {vat_return.period_start} - {vat_return.period_end} as submitted "
           f"(field 20 = {vat_return.fields['20']})", {"sars_reference": sars_reference})
    return vat_return


def reopen(db: Session, actor: Actor, return_id: int, reason: str) -> VatReturn:
    vat_return = db.get(VatReturn, return_id)
    if vat_return is None or vat_return.status != "SUBMITTED":
        raise NotFound("Submitted VAT return not found")
    later = db.execute(select(VatReturn).where(VatReturn.period_start > vat_return.period_end,
                                               VatReturn.status == "SUBMITTED")).scalars().first()
    if later:
        raise Conflict("Re-open the later returns first")
    if vat_return.gl_transaction_id:
        posting.reverse(db, actor, vat_return.gl_transaction_id, reversal_date=max(date.today(), vat_return.period_end),
                        description="Reversal of VAT transfer (return re-opened)")
    vat_return.status = "DRAFT"
    vat_return.gl_transaction_id = None
    company = get_company(db)
    previous = db.execute(select(func.max(VatReturn.period_end)).where(VatReturn.status == "SUBMITTED",
                                                                      VatReturn.id != vat_return.id)).scalar()
    company.vat_lock_date = previous
    record(db, actor, "reopen", "vat_return", vat_return.id, "Re-opened VAT return", {"reason": reason})
    return vat_return


__all__ = ["compute", "prepare", "submit", "reopen", "current_period", "map_entry", "periods"]
