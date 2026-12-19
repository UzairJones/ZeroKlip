"""Quotes, tax invoices, credit notes, bad-debt write-offs, purchase orders and supplier documents.

Posting rules (all amounts in rand at the document's exchange rate):
  INVOICE               Dr customer control (total)  Cr income (excl.)  Cr VAT output
  CREDIT_NOTE           the reverse of an invoice
  WRITE_OFF             Dr bad debts (excl.)  Dr VAT output  Cr customer control   (VAT201 field 17)
  SUPPLIER_INVOICE      Dr expense/asset/inventory (excl.)  Dr VAT input  Cr supplier control
  SUPPLIER_CREDIT_NOTE  the reverse of a supplier invoice
Stock items also move inventory at weighted average cost (Dr cost of sales, Cr inventory on sale).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Forbidden, Invalid, NotFound
from zeroklip.models import (
    Account,
    Currency,
    Customer,
    Document,
    DocumentLine,
    ExchangeRate,
    Item,
    Supplier,
    TaxCode,
)
from zeroklip.models.documents import POSTABLE_TYPES, PURCHASE_TYPES, SALES_TYPES
from zeroklip.money import ZERO, money, quantize, tax_from_exclusive, tax_from_inclusive
from zeroklip.services import allocations, inventory, numbering, posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company, system_account

LABELS = {
    "QUOTE": "Quotation", "INVOICE": "Tax invoice", "CREDIT_NOTE": "Credit note",
    "WRITE_OFF": "Bad debt write-off", "PURCHASE_ORDER": "Purchase order",
    "SUPPLIER_INVOICE": "Supplier invoice", "SUPPLIER_CREDIT_NOTE": "Supplier credit note",
}
NUMBER_ON_CREATE = {"QUOTE", "PURCHASE_ORDER"}
VAT_KIND = {"INVOICE": "sale", "CREDIT_NOTE": "sale_credit", "WRITE_OFF": "bad_debt",
            "SUPPLIER_INVOICE": "purchase", "SUPPLIER_CREDIT_NOTE": "purchase_credit"}
NON_LINE_ACCOUNT_KEYS = {"AR_CONTROL", "AP_CONTROL", "VAT_INPUT", "VAT_OUTPUT", "VAT_CONTROL"}


def compute_line(quantity: Decimal, unit_price: Decimal, discount: Decimal, code: TaxCode | None,
                 tax_inclusive: bool) -> tuple[Decimal, Decimal, Decimal]:
    """(excl. VAT, VAT, incl. VAT) for one line, rounded to cents per line."""
    amount = money(quantity * unit_price * (Decimal(100) - (discount or ZERO)) / Decimal(100))
    rate = code.rate if code is not None else ZERO
    if tax_inclusive:
        tax = tax_from_inclusive(amount, rate)
        return amount - tax, tax, amount
    tax = tax_from_exclusive(amount, rate)
    return amount, tax, amount + tax


def address_block(party) -> str:
    parts = [party.address, " ".join(p for p in (party.city, party.postal_code) if p)]
    if party.country and party.country != "South Africa":
        parts.append(party.country)
    return "\n".join(p for p in parts if p)


def default_rate(db: Session, currency_code: str, on: date) -> Decimal | None:
    if currency_code == "ZAR":
        return Decimal(1)
    rate = db.execute(select(ExchangeRate).where(ExchangeRate.currency_code == currency_code,
                                                 ExchangeRate.rate_date <= on)
                      .order_by(ExchangeRate.rate_date.desc()).limit(1)).scalar_one_or_none()
    return rate.rate if rate else None


def _check_line_account(account: Account | None, doc_type: str, index: int) -> None:
    if account is None or not account.is_active:
        raise Invalid(f"Line {index}: choose an active account")
    if account.system_key in NON_LINE_ACCOUNT_KEYS or account.sub_type in ("BANK", "CREDIT_CARD"):
        raise Invalid(f"Line {index}: {account.code} {account.name} cannot be used on a document line")
    if doc_type in ("INVOICE", "CREDIT_NOTE", "QUOTE") and account.account_type != "INCOME":
        raise Invalid(f"Line {index}: sales lines go to an income account (not {account.code} {account.name})")


def save(db: Session, actor: Actor, doc_type: str, data, doc_id: int | None = None) -> Document:
    if doc_type not in LABELS:
        raise Invalid("Unknown document type")
    company = get_company(db)
    sales = doc_type in SALES_TYPES
    if doc_id is None:
        doc = Document(doc_type=doc_type, status="DRAFT", created_by_id=actor.user_id)
    else:
        doc = db.get(Document, doc_id)
        if doc is None or doc.doc_type != doc_type:
            raise NotFound(f"{LABELS[doc_type]} not found")
        if doc.status not in ("DRAFT", "TEMPLATE") and doc_type not in NUMBER_ON_CREATE:
            raise Conflict("Posted documents cannot be changed; issue a credit note instead")
        if doc_type in NUMBER_ON_CREATE and doc.status in ("CONVERTED",):
            raise Conflict("This document has been converted and can no longer be changed")
        doc.created_by_id = actor.user_id  # segregation of duties: whoever last changed a draft needs someone else to post it

    if sales:
        party = db.get(Customer, data.party_id)
        if party is None or not party.is_active:
            raise Invalid("Choose an active customer")
        doc.customer_id, doc.supplier_id = party.id, None
    else:
        party = db.get(Supplier, data.party_id)
        if party is None or not party.is_active:
            raise Invalid("Choose an active supplier")
        doc.supplier_id, doc.customer_id = party.id, None

    currency = db.get(Currency, party.currency_code)
    if currency is None:
        raise Invalid("The party's currency is not set up")
    doc.currency_code = party.currency_code
    if doc.currency_code == "ZAR":
        doc.exchange_rate = Decimal(1)
    else:
        rate = data.exchange_rate or default_rate(db, doc.currency_code, data.doc_date)
        if not rate or rate <= 0:
            raise Invalid(f"Enter the exchange rate (rand per {doc.currency_code}) for {data.doc_date.isoformat()}")
        doc.exchange_rate = quantize(rate, 6)

    doc.doc_date = data.doc_date
    terms = party.payment_terms_days if party.payment_terms_days is not None else 30
    doc.due_date = data.due_date or (data.doc_date + timedelta(days=terms if doc_type != "QUOTE" else 30))
    doc.reference = data.reference
    doc.tax_inclusive = data.tax_inclusive
    doc.notes = data.notes
    doc.terms = data.terms if data.terms is not None else (company.invoice_terms if sales else None)
    doc.reason = data.reason
    doc.valid_tax_invoice = data.valid_tax_invoice if not sales else True
    doc.is_opening_balance = data.is_opening_balance
    doc.party_name = party.name
    doc.party_address = address_block(party)
    doc.party_vat_number = party.vat_number

    if doc_type in ("CREDIT_NOTE", "SUPPLIER_CREDIT_NOTE", "WRITE_OFF") and not (data.reason or "").strip():
        raise Invalid("Give the reason for the credit (it is printed on the credit note, VAT Act s21(3))")
    if doc_type == "SUPPLIER_INVOICE" and not (data.reference or "").strip():
        raise Invalid("Enter the supplier's invoice number as the reference")
    doc.related_document_id = None
    if data.related_document_id:
        related = db.get(Document, data.related_document_id)
        expected = {"CREDIT_NOTE": "INVOICE", "WRITE_OFF": "INVOICE", "SUPPLIER_CREDIT_NOTE": "SUPPLIER_INVOICE",
                    "INVOICE": "QUOTE", "SUPPLIER_INVOICE": "PURCHASE_ORDER"}.get(doc_type)
        if related is None or related.doc_type != expected:
            raise Invalid("The linked document is not of the right type")
        if (related.customer_id, related.supplier_id) != (doc.customer_id, doc.supplier_id):
            raise Invalid("The linked document belongs to a different customer/supplier")
        doc.related_document_id = related.id
    elif doc_type == "WRITE_OFF":
        raise Invalid("Choose the invoice being written off")

    if not data.lines:
        raise Invalid("Add at least one line")
    if data.is_opening_balance and doc_type not in ("INVOICE", "SUPPLIER_INVOICE", "CREDIT_NOTE",
                                                    "SUPPLIER_CREDIT_NOTE"):
        raise Invalid("Only invoices and credit notes can be opening balances")

    if doc.id is not None:
        doc.lines.clear()
        db.flush()
    totals = defaultdict(lambda: ZERO)
    for index, line in enumerate(data.lines, start=1):
        item = db.get(Item, line.item_id) if line.item_id else None
        if line.item_id and item is None:
            raise Invalid(f"Line {index}: item not found")
        tax_code_id = line.tax_code_id or (item and (item.sales_tax_code_id if sales else item.purchase_tax_code_id))
        account_id = line.account_id or (item and (item.income_account_id if sales else item.expense_account_id))
        if item and item.item_type == "STOCK" and not sales:
            account_id = system_account(db, "INVENTORY").id
        if not account_id and not sales and party.default_account_id:
            account_id = party.default_account_id
        if doc_type == "WRITE_OFF":
            account_id = system_account(db, "BAD_DEBTS").id
        if data.is_opening_balance:
            account_id = system_account(db, "OPENING_BALANCE").id
            tax_code_id = None
        code = db.get(TaxCode, tax_code_id) if tax_code_id else None
        if code is not None:
            if code.tax_only:
                raise Invalid(f"Line {index}: {code.code} is for journals only")
            wanted = "OUTPUT" if sales else "INPUT"
            if code.direction != wanted:
                raise Invalid(f"Line {index}: use a {'sales' if sales else 'purchase'} VAT code (not {code.code})")
            if sales and code.rate > 0 and not company.vat_registered:
                raise Invalid(f"Line {index}: the company is not registered for VAT and cannot charge VAT")
        elif company.vat_registered and not data.is_opening_balance and doc_type not in NUMBER_ON_CREATE:
            raise Invalid(f"Line {index}: choose a VAT code")
        if doc_type not in NUMBER_ON_CREATE:
            account = db.get(Account, account_id) if account_id else None
            if not data.is_opening_balance and doc_type != "WRITE_OFF":
                _check_line_account(account, doc_type, index)
        if line.quantity <= 0:
            raise Invalid(f"Line {index}: quantity must be more than zero")
        subtotal, tax, total = compute_line(line.quantity, line.unit_price, line.discount_percent, code,
                                            doc.tax_inclusive)
        base_subtotal = money(subtotal * doc.exchange_rate)
        base_tax = money(tax * doc.exchange_rate)
        doc.lines.append(DocumentLine(
            line_no=index, item_id=item.id if item else None,
            description=(line.description or (item.name if item else "")).strip() or "-",
            quantity=quantize(line.quantity, 4), unit_price=quantize(line.unit_price, 4),
            discount_percent=quantize(line.discount_percent or ZERO, 4), tax_code_id=code.id if code else None,
            account_id=account_id, cost_centre_id=line.cost_centre_id, subtotal=subtotal, tax_amount=tax,
            total=total, base_subtotal=base_subtotal, base_tax=base_tax,
        ))
        totals["subtotal"] += subtotal
        totals["tax"] += tax
        totals["total"] += total
        totals["base_subtotal"] += base_subtotal
        totals["base_tax"] += base_tax
    doc.subtotal, doc.tax_total, doc.total = totals["subtotal"], totals["tax"], totals["total"]
    doc.base_subtotal, doc.base_tax = totals["base_subtotal"], totals["base_tax"]
    doc.base_total = doc.base_subtotal + doc.base_tax
    if doc.total <= 0:
        raise Invalid("The document total must be more than zero")
    if doc_type in NUMBER_ON_CREATE and not doc.number:
        doc.number = numbering.next_number(db, doc_type)
    if doc.id is None:
        db.add(doc)
    db.flush()
    record(db, actor, "save", "document", doc.id, f"Saved {LABELS[doc_type].lower()} {doc.number or '(draft)'}",
           {"doc_type": doc_type, "total": doc.total, "currency": doc.currency_code})
    return doc


def post(db: Session, actor: Actor, doc_id: int) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    if doc.doc_type not in POSTABLE_TYPES:
        raise Invalid(f"{LABELS[doc.doc_type]}s are not posted to the ledger")
    if doc.status != "DRAFT":
        raise Conflict("This document is already posted")
    company = get_company(db)
    if company.segregation_of_duties and doc.created_by_id == actor.user_id:
        raise Forbidden("Segregation of duties is on: another user must post a document you captured")
    sales = doc.doc_type in SALES_TYPES
    if doc.doc_type == "SUPPLIER_INVOICE":
        duplicate = db.execute(select(Document.id).where(
            Document.doc_type == "SUPPLIER_INVOICE", Document.supplier_id == doc.supplier_id,
            Document.status == "POSTED", Document.reference == doc.reference)).first()
        if duplicate:
            raise Conflict(f"Supplier invoice {doc.reference} from this supplier is already captured")
    if doc.doc_type == "WRITE_OFF":
        invoice = db.get(Document, doc.related_document_id)
        left = allocations.outstanding(db, invoice)
        if doc.total > left:
            raise Invalid(f"Only {left} is outstanding on {invoice.number}; write off at most that")

    doc.number = numbering.next_number(db, doc.doc_type)
    draft = posting.Draft()
    party = {"customer_id": doc.customer_id} if sales else {"supplier_id": doc.supplier_id}
    control = system_account(db, "AR_CONTROL" if sales else "AP_CONTROL").id
    # +1: the document increases the account balances in its "normal" direction.
    direction = -1 if doc.doc_type in ("CREDIT_NOTE", "WRITE_OFF", "SUPPLIER_CREDIT_NOTE") else 1
    vat_by_code: dict[int, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
    stock_moves = []
    for line in doc.lines:
        code = db.get(TaxCode, line.tax_code_id) if line.tax_code_id else None
        claimable = code is None or code.claimable or sales
        line_amount = line.base_subtotal + (ZERO if claimable else line.base_tax)
        description = line.description[:300]
        # Sales credit the line account (credit notes and write-offs debit it: direction -1);
        # purchases debit it (supplier credit notes credit it).
        sign = -direction if sales else direction
        draft.add(line.account_id, sign * line_amount, description=description,
                  tax_code_id=line.tax_code_id, cost_centre_id=line.cost_centre_id)
        if code is not None and claimable and (line.base_tax or line.base_subtotal):
            vat_by_code[code.id][0] += line.base_subtotal
            vat_by_code[code.id][1] += line.base_tax
        item = db.get(Item, line.item_id) if line.item_id else None
        if item is not None and item.item_type == "STOCK" and not doc.is_opening_balance:
            stock_moves.append((item, line))
    for code_id, (base, tax) in vat_by_code.items():
        code = db.get(TaxCode, code_id)
        vat_account = system_account(db, "VAT_OUTPUT" if code.direction == "OUTPUT" else "VAT_INPUT").id
        if tax:
            sign = -direction if sales else direction
            draft.add(vat_account, sign * tax, description=f"VAT {code.code}", tax_code_id=code_id)
        draft.vat.append(posting.Vat(
            tax_code_id=code_id, kind=VAT_KIND[doc.doc_type], base_amount=base, tax_amount=tax,
            vat_account_id=vat_account, reference=doc.number, **party,
        ))
    control_amount = doc.base_total if sales else -doc.base_total
    foreign = doc.total if sales else -doc.total
    draft.add(control, direction * control_amount, **party, currency_code=doc.currency_code,
              foreign_amount=direction * foreign, description=f"{LABELS[doc.doc_type]} {doc.number}")

    movements = []
    for item, line in stock_moves:
        if doc.doc_type == "INVOICE":
            value, movement = inventory.stock_out(db, item, line.quantity, doc.doc_date, "document", doc.id, doc.number)
            cogs = item.expense_account_id or system_account(db, "COST_OF_SALES").id
            draft.debit(cogs, value, description=f"Cost of sales {item.code}")
            draft.credit(system_account(db, "INVENTORY").id, value, description=f"Stock issued {item.code}")
            line.cost_value = value
        elif doc.doc_type == "CREDIT_NOTE":
            value = money(line.quantity * (item.average_cost or ZERO))
            movement = inventory.stock_in(db, item, line.quantity, value, doc.doc_date, "document", doc.id, doc.number)
            cogs = item.expense_account_id or system_account(db, "COST_OF_SALES").id
            draft.debit(system_account(db, "INVENTORY").id, value, description=f"Stock returned {item.code}")
            draft.credit(cogs, value, description=f"Cost of sales reversed {item.code}")
            line.cost_value = value
        elif doc.doc_type == "SUPPLIER_INVOICE":
            movement = inventory.stock_in(db, item, line.quantity, line.base_subtotal, doc.doc_date, "document",
                                          doc.id, doc.number)
        elif doc.doc_type == "SUPPLIER_CREDIT_NOTE":
            if line.quantity > item.quantity_on_hand and not company.allow_negative_stock:
                raise Invalid(f"Only {item.quantity_on_hand.normalize()} of {item.code} in stock to return")
            item.quantity_on_hand -= line.quantity
            from zeroklip.models import StockMovement

            movement = StockMovement(item_id=item.id, movement_date=doc.doc_date, quantity=-line.quantity,
                                     unit_cost=quantize(line.base_subtotal / line.quantity, 4),
                                     value=-line.base_subtotal, balance_quantity=item.quantity_on_hand,
                                     source_type="document", source_id=doc.id, reference=doc.number)
            db.add(movement)
        else:
            continue
        movements.append(movement)

    if draft.difference != 0:  # pragma: no cover - defensive; lines are built to balance
        raise Invalid(f"Internal error: document does not balance by {draft.difference}")
    txn = posting.post(
        db, actor, txn_date=doc.doc_date, source_type=doc.doc_type.lower(), source_id=doc.id,
        description=f"{LABELS[doc.doc_type]} {doc.number}" + (" (opening balance)" if doc.is_opening_balance else ""),
        lines=draft.lines, vat=draft.vat, reference=doc.number,
    )
    for movement in movements:
        movement.gl_transaction_id = txn.id
    doc.status = "POSTED"
    doc.gl_transaction_id = txn.id
    doc.posted_by_id = actor.user_id
    doc.posted_at = utcnow()
    db.flush()

    if doc.related_document_id and doc.doc_type in ("CREDIT_NOTE", "WRITE_OFF", "SUPPLIER_CREDIT_NOTE"):
        target = db.get(Document, doc.related_document_id)
        if target.status == "POSTED":
            amount = min(doc.total, allocations.outstanding(db, target))
            if amount > 0:
                allocations.allocate(db, actor, doc, target, amount, doc.doc_date)
    if doc.related_document_id and doc.doc_type in ("INVOICE", "SUPPLIER_INVOICE"):
        origin = db.get(Document, doc.related_document_id)
        if origin and origin.doc_type in ("QUOTE", "PURCHASE_ORDER"):
            origin.status = "CONVERTED"
    record(db, actor, "post", "document", doc.id, f"Posted {LABELS[doc.doc_type].lower()} {doc.number}",
           {"total": doc.total, "currency": doc.currency_code})
    return doc


def convert(db: Session, actor: Actor, doc_id: int) -> Document:
    """Quote -> draft invoice; purchase order -> draft supplier invoice."""
    origin = db.get(Document, doc_id)
    if origin is None or origin.doc_type not in ("QUOTE", "PURCHASE_ORDER"):
        raise NotFound("Quote or purchase order not found")
    if origin.status in ("CONVERTED", "DECLINED", "CANCELLED"):
        raise Conflict(f"This {LABELS[origin.doc_type].lower()} is {origin.status.lower()}")
    new_type = "INVOICE" if origin.doc_type == "QUOTE" else "SUPPLIER_INVOICE"
    doc = _copy(db, actor, origin, new_type)
    doc.related_document_id = origin.id
    doc.reference = origin.reference if new_type == "INVOICE" else None
    origin.status = "CONVERTED"
    record(db, actor, "convert", "document", origin.id, f"Converted {origin.number} to a draft {LABELS[new_type].lower()}")
    return doc


def _copy(db: Session, actor: Actor, origin: Document, new_type: str) -> Document:
    doc = Document(
        doc_type=new_type, status="DRAFT", customer_id=origin.customer_id, supplier_id=origin.supplier_id,
        doc_date=date.today(), due_date=None, reference=origin.reference, currency_code=origin.currency_code,
        exchange_rate=origin.exchange_rate, tax_inclusive=origin.tax_inclusive, party_name=origin.party_name,
        party_address=origin.party_address, party_vat_number=origin.party_vat_number, subtotal=origin.subtotal,
        tax_total=origin.tax_total, total=origin.total, base_subtotal=origin.base_subtotal,
        base_tax=origin.base_tax, base_total=origin.base_total, notes=origin.notes, terms=origin.terms,
        created_by_id=actor.user_id,
    )
    party = db.get(Customer, origin.customer_id) if origin.customer_id else db.get(Supplier, origin.supplier_id)
    doc.due_date = doc.doc_date + timedelta(days=party.payment_terms_days or 30)
    for line in origin.lines:
        doc.lines.append(DocumentLine(
            line_no=line.line_no, item_id=line.item_id, description=line.description, quantity=line.quantity,
            unit_price=line.unit_price, discount_percent=line.discount_percent, tax_code_id=line.tax_code_id,
            account_id=line.account_id, cost_centre_id=line.cost_centre_id, subtotal=line.subtotal,
            tax_amount=line.tax_amount, total=line.total, base_subtotal=line.base_subtotal, base_tax=line.base_tax,
        ))
    db.add(doc)
    if new_type in NUMBER_ON_CREATE:
        doc.number = numbering.next_number(db, new_type)
    db.flush()
    return doc


def duplicate(db: Session, actor: Actor, doc_id: int) -> Document:
    origin = db.get(Document, doc_id)
    if origin is None:
        raise NotFound("Document not found")
    if origin.doc_type == "WRITE_OFF":
        raise Invalid("Write-offs cannot be duplicated")
    doc = _copy(db, actor, origin, origin.doc_type)
    if origin.doc_type == "SUPPLIER_INVOICE":
        doc.reference = None
    record(db, actor, "duplicate", "document", doc.id, f"Copied {origin.number or origin.id} to a new draft")
    return doc


def credit_note_for(db: Session, actor: Actor, invoice_id: int) -> Document:
    invoice = db.get(Document, invoice_id)
    if invoice is None or invoice.doc_type not in ("INVOICE", "SUPPLIER_INVOICE") or invoice.status != "POSTED":
        raise NotFound("Posted invoice not found")
    new_type = "CREDIT_NOTE" if invoice.doc_type == "INVOICE" else "SUPPLIER_CREDIT_NOTE"
    doc = _copy(db, actor, invoice, new_type)
    doc.related_document_id = invoice.id
    doc.reference = invoice.number if new_type == "CREDIT_NOTE" else None
    doc.reason = None
    record(db, actor, "create", "document", doc.id, f"Started a credit note for {invoice.number}")
    return doc


def set_status(db: Session, actor: Actor, doc_id: int, status: str) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    allowed = {"QUOTE": {"DRAFT", "SENT", "ACCEPTED", "DECLINED"},
               "PURCHASE_ORDER": {"DRAFT", "SENT", "CANCELLED"}}.get(doc.doc_type)
    if not allowed or status not in allowed:
        raise Invalid("That status change is not allowed")
    if doc.status == "CONVERTED":
        raise Conflict("Converted documents cannot change status")
    doc.status = status
    record(db, actor, "status", "document", doc.id, f"Marked {doc.number} as {status.lower()}")
    return doc


def delete(db: Session, actor: Actor, doc_id: int) -> None:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    if doc.doc_type in POSTABLE_TYPES and doc.status != "DRAFT":
        raise Conflict("Posted documents cannot be deleted; issue a credit note instead")
    if doc.status == "CONVERTED":
        raise Conflict("Converted documents are kept for the audit trail")
    if db.execute(select(Document.id).where(Document.related_document_id == doc.id)).first():
        raise Conflict("Another document refers to this one")
    record(db, actor, "delete", "document", doc.id, f"Deleted draft {LABELS[doc.doc_type].lower()} {doc.number or ''}")
    db.delete(doc)


def is_purchase(doc_type: str) -> bool:
    return doc_type in PURCHASE_TYPES
