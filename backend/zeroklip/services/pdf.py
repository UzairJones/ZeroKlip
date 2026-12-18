"""PDF output: tax invoices, credit notes, quotes, purchase orders, statements, payslips, remittances.

A tax invoice carries what VAT Act s20(4) requires: the words "Tax Invoice"; the
supplier's name, address and VAT number; the recipient's name, address and VAT
number; a serial number and date; a description, quantity, the value, the VAT
and the total. Credit notes carry the s21(3) particulars, including the reason.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fpdf import FPDF
from sqlalchemy.orm import Session

from zeroklip.models import BankAccount, Company, Document, Employee, PayItem, Payment, PayrollRun, Payslip, TaxCode
from zeroklip.money import fmt_amount
from zeroklip.services import allocations
from zeroklip.services.company import get_company

TITLES = {"QUOTE": "QUOTATION", "CREDIT_NOTE": "CREDIT NOTE", "PURCHASE_ORDER": "PURCHASE ORDER",
          "WRITE_OFF": "BAD DEBT WRITE-OFF (INTERNAL)", "SUPPLIER_INVOICE": "SUPPLIER INVOICE (CAPTURED)",
          "SUPPLIER_CREDIT_NOTE": "SUPPLIER CREDIT NOTE (CAPTURED)"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def t(value) -> str:
    """Core PDF fonts are Latin-1: replace anything else."""
    if value is None:
        return ""
    return str(value).replace("–", "-").replace("—", "-").replace("’", "'").encode(
        "latin-1", "replace").decode("latin-1")


def num(value: Decimal | None, places: int = 2) -> str:
    if value is None:
        return ""
    text = f"{abs(value):,.{places}f}".replace(",", " ")
    return f"-{text}" if value < 0 else text


class Pdf(FPDF):
    def __init__(self, company: Company):
        super().__init__(format="A4", unit="mm")
        self.company = company
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(True, margin=18)
        self.alias_nb_pages()
        self.set_title(company.legal_name)
        self.set_creator("ZeroKlip")

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(110)
        reg = []
        if self.company.registration_number:
            reg.append(f"Reg. no. {self.company.registration_number}")
        if self.company.vat_registered and self.company.vat_number:
            reg.append(f"VAT no. {self.company.vat_number}")
        reg.append(f"Page {self.page_no()}/{{nb}}")
        self.cell(0, 5, t(f"{self.company.legal_name}  |  " + "  |  ".join(reg)), align="C")
        self.set_text_color(0)


def _company_block(pdf: Pdf, company: Company) -> None:
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(105, 7, t(company.trading_name or company.legal_name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    lines = []
    if company.trading_name and company.trading_name != company.legal_name:
        lines.append(company.legal_name)
    for part in (company.physical_address or "").splitlines():
        lines.append(part)
    lines.append(" ".join(p for p in (company.city, company.postal_code) if p))
    ids = []
    if company.registration_number:
        ids.append(f"Reg. no. {company.registration_number}")
    if company.vat_registered and company.vat_number:
        ids.append(f"VAT no. {company.vat_number}")
    if ids:
        lines.append("   ".join(ids))
    contact = "   ".join(p for p in (company.phone, company.email) if p)
    if contact:
        lines.append(contact)
    for line in lines:
        if line.strip():
            pdf.cell(105, 4.2, t(line), new_x="LMARGIN", new_y="NEXT")


def _bank_details(db: Session, company: Company) -> list[str]:
    bank = db.get(BankAccount, company.default_bank_account_id) if company.default_bank_account_id else None
    if bank is None or not bank.account_number:
        return []
    return [f"Bank: {bank.bank_name or ''}", f"Account name: {company.legal_name}",
            f"Account number: {bank.account_number}", f"Branch code: {bank.branch_code or ''}"]


def document_pdf(db: Session, doc: Document) -> bytes:
    company = get_company(db)
    pdf = Pdf(company)
    pdf.add_page()
    title = TITLES.get(doc.doc_type) or ("TAX INVOICE" if company.vat_registered else "INVOICE")
    if doc.doc_type == "CREDIT_NOTE" and company.vat_registered:
        title = "CREDIT NOTE"
    top = pdf.get_y()
    _company_block(pdf, company)
    after_company = pdf.get_y()
    pdf.set_xy(120, top)
    pdf.set_font("Helvetica", "B", 17)
    pdf.cell(75, 9, t(title), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    meta = [("Number", doc.number or "DRAFT"), ("Date", doc.doc_date.isoformat())]
    if doc.due_date and doc.doc_type in ("INVOICE", "SUPPLIER_INVOICE"):
        meta.append(("Due date", doc.due_date.isoformat()))
    if doc.due_date and doc.doc_type == "QUOTE":
        meta.append(("Valid until", doc.due_date.isoformat()))
    if doc.reference:
        meta.append(("Your reference" if doc.customer_id else "Supplier reference", doc.reference))
    if doc.currency_code != "ZAR":
        meta.append(("Currency", doc.currency_code))
    for label, value in meta:
        pdf.set_x(120)
        pdf.cell(35, 5, t(label), align="R")
        pdf.cell(40, 5, t(value), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(after_company, pdf.get_y()) + 5)

    if doc.status == "DRAFT" and doc.doc_type in ("INVOICE", "CREDIT_NOTE"):
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(180, 0, 0)
        pdf.cell(0, 6, "DRAFT - NOT A VALID TAX DOCUMENT UNTIL POSTED", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.set_text_color(0)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Bill to" if doc.customer_id else "Supplier", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(110, 4.5, t(doc.party_name), new_x="LMARGIN", new_y="NEXT")
    if doc.party_address:
        pdf.multi_cell(110, 4.5, t(doc.party_address), new_x="LMARGIN", new_y="NEXT")
    if doc.party_vat_number:
        pdf.cell(110, 4.5, t(f"VAT no. {doc.party_vat_number}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    if doc.doc_type in ("CREDIT_NOTE", "SUPPLIER_CREDIT_NOTE", "WRITE_OFF") and doc.related_document_id:
        original = db.get(Document, doc.related_document_id)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5, t(f"Relates to invoice {original.number} dated {original.doc_date.isoformat()}"),
                 new_x="LMARGIN", new_y="NEXT")
    if doc.reason:
        pdf.multi_cell(0, 5, t(f"Reason: {doc.reason}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

    codes = {c.id: c for c in db.query(TaxCode).all()}
    pdf.set_font("Helvetica", "", 8.5)
    with pdf.table(col_widths=(70, 14, 22, 12, 12, 22, 18, 22), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT", "CENTER",
                                                                           "RIGHT", "RIGHT", "RIGHT"),
                   line_height=5, first_row_as_headings=True) as table:
        head = table.row()
        for label in ("Description", "Qty", "Unit price", "Disc", "VAT", "Excl. VAT", "VAT", "Incl. VAT"):
            head.cell(label)
        for line in doc.lines:
            code = codes.get(line.tax_code_id)
            r = table.row()
            r.cell(t(line.description))
            r.cell(num(line.quantity, 2))
            r.cell(num(line.unit_price, 2))
            r.cell(num(line.discount_percent, 1) if line.discount_percent else "")
            r.cell(t(f"{code.rate.normalize()}%" if code else "-"))
            r.cell(num(line.subtotal))
            r.cell(num(line.tax_amount))
            r.cell(num(line.total))
    pdf.ln(3)
    pdf.set_font("Helvetica", "", 9.5)
    for label, value, bold in (("Total excluding VAT", doc.subtotal, False), ("VAT", doc.tax_total, False),
                               ("Total", doc.total, True)):
        pdf.set_font("Helvetica", "B" if bold else "", 10 if bold else 9.5)
        pdf.set_x(110)
        pdf.cell(50, 6, t(label), align="R")
        pdf.cell(35, 6, t(fmt_amount(value, doc.currency_code)), align="R", new_x="LMARGIN", new_y="NEXT")
    if doc.currency_code != "ZAR":
        pdf.set_font("Helvetica", "", 8)
        pdf.ln(1)
        pdf.multi_cell(0, 4.2, t(
            f"Exchange rate: 1 {doc.currency_code} = R {doc.exchange_rate:.6f}. Rand equivalent: excl. VAT "
            f"{fmt_amount(doc.base_subtotal)}, VAT {fmt_amount(doc.base_tax)}, total {fmt_amount(doc.base_total)}."),
            new_x="LMARGIN", new_y="NEXT")
    if doc.customer_id and doc.doc_type == "INVOICE":
        outstanding = allocations.outstanding(db, doc) if doc.status == "POSTED" else doc.total
        if outstanding != doc.total:
            pdf.set_font("Helvetica", "", 9)
            pdf.set_x(110)
            pdf.cell(50, 6, "Amount due", align="R")
            pdf.cell(35, 6, t(fmt_amount(outstanding, doc.currency_code)), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    if doc.customer_id and doc.doc_type in ("INVOICE", "QUOTE"):
        bank = _bank_details(db, company)
        if bank:
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 5, "Banking details", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 8.5)
            for line in bank + [f"Payment reference: {doc.number or ''}"]:
                pdf.cell(0, 4.2, t(line), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
    for text in (doc.terms, doc.notes if doc.customer_id else None, company.invoice_footer if doc.customer_id else None):
        if text:
            pdf.set_font("Helvetica", "", 8)
            pdf.multi_cell(0, 4.2, t(text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
    return bytes(pdf.output())


def statement_pdf(db: Session, statement: dict) -> bytes:
    company = get_company(db)
    pdf = Pdf(company)
    pdf.add_page()
    top = pdf.get_y()
    _company_block(pdf, company)
    after = pdf.get_y()
    pdf.set_xy(120, top)
    pdf.set_font("Helvetica", "B", 17)
    pdf.cell(75, 9, "STATEMENT", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_x(120)
    pdf.cell(75, 5, t(statement["subtitle"]), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(after, pdf.get_y()) + 5)
    party = statement["meta"]["party"]
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, t(party["name"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for line in ((party.get("address") or "").splitlines() + [" ".join(p for p in (party.get("city"), party.get("postal_code")) if p)]):
        if line.strip():
            pdf.cell(0, 4.5, t(line), new_x="LMARGIN", new_y="NEXT")
    if party.get("vat_number"):
        pdf.cell(0, 4.5, t(f"VAT no. {party['vat_number']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "", 8.5)
    with pdf.table(col_widths=(22, 62, 32, 22, 22, 25), text_align=("LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT"),
                   line_height=5, first_row_as_headings=True) as table:
        head = table.row()
        for label in ("Date", "Transaction", "Reference", "Debit", "Credit", "Balance"):
            head.cell(label)
        for item in statement["rows"]:
            c = item["cells"]
            r = table.row()
            r.cell(t(c.get("date") and str(c.get("date"))))
            r.cell(t(c.get("description")))
            r.cell(t(c.get("reference")))
            r.cell(num(c.get("debit")))
            r.cell(num(c.get("credit")))
            r.cell(num(c.get("balance")))
    pdf.ln(4)
    ageing = statement["meta"]["ageing"]
    pdf.set_font("Helvetica", "B", 8.5)
    with pdf.table(col_widths=(30, 30, 30, 30, 30, 35), text_align="RIGHT", line_height=5,
                   first_row_as_headings=True) as table:
        head = table.row()
        for label in list(ageing) + ["Amount due"]:
            head.cell(label)
        r = table.row()
        for value in ageing.values():
            r.cell(num(value))
        r.cell(t(fmt_amount(statement["meta"]["closing"], party["currency"])))
    bank = _bank_details(db, company)
    if bank:
        pdf.ln(4)
        pdf.set_font("Helvetica", "", 8.5)
        for line in bank:
            pdf.cell(0, 4.2, t(line), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def payslip_pdf(db: Session, payslip: Payslip, ytd: dict) -> bytes:
    """Payslip with the particulars BCEA s33(1) asks for."""
    company = get_company(db)
    run = db.get(PayrollRun, payslip.run_id)
    employee = db.get(Employee, payslip.employee_id)
    pdf = Pdf(company)
    pdf.add_page()
    top = pdf.get_y()
    _company_block(pdf, company)
    after = pdf.get_y()
    pdf.set_xy(120, top)
    pdf.set_font("Helvetica", "B", 17)
    pdf.cell(75, 9, "PAYSLIP", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for label, value in (("Period", f"{MONTHS[run.period_month - 1]} {run.period_year}"),
                         ("Pay date", run.pay_date.isoformat()), ("Tax year", f"{run.tax_year - 1}/{run.tax_year}")):
        pdf.set_x(120)
        pdf.cell(35, 5, label, align="R")
        pdf.cell(40, 5, t(value), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(after, pdf.get_y()) + 4)
    pdf.set_font("Helvetica", "", 9)
    details = [("Employee", f"{employee.full_name} ({employee.employee_number})"),
               ("Occupation", employee.job_title or ""), ("Department", employee.department or ""),
               ("Engaged", employee.start_date.isoformat()),
               ("Tax number", ("******" + employee.tax_number[-4:]) if employee.tax_number else "Not supplied"),
               ("Ordinary hours", f"{payslip.hours_worked or employee.hours_per_month}")]
    for label, value in details:
        pdf.cell(35, 4.8, label)
        pdf.cell(0, 4.8, t(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    items = {i.id: i for i in db.query(PayItem).all()}
    earnings = [(items[l.pay_item_id], l) for l in payslip.lines if items[l.pay_item_id].kind == "EARNING"]
    deductions = [(items[l.pay_item_id], l) for l in payslip.lines if items[l.pay_item_id].kind == "DEDUCTION"]
    benefits = [(items[l.pay_item_id], l) for l in payslip.lines if items[l.pay_item_id].kind in ("FRINGE_BENEFIT", "EMPLOYER_CONTRIBUTION")]
    rows = [("Earnings", None, True)] + [(f"{i.name}{(' - ' + l.note) if l.note else ''}", l.amount, False) for i, l in earnings]
    rows += [("Total earnings", payslip.gross_earnings, True), ("Deductions", None, True)]
    rows += [(i.name, l.amount, False) for i, l in deductions]
    rows += [("PAYE (income tax)", payslip.paye, False), ("UIF (employee 1%)", payslip.uif_employee, False),
             ("Total deductions", payslip.total_deductions, True), ("NET PAY", payslip.net_pay, True)]
    for label, value, bold in rows:
        pdf.set_font("Helvetica", "B" if bold else "", 9.5 if bold else 9)
        pdf.cell(120, 5.5, t(label))
        pdf.cell(60, 5.5, num(value) if value is not None else "", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Employer contributions (not deducted from your pay)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for label, value in [(i.name, l.amount) for i, l in benefits] + [("UIF (employer 1%)", payslip.uif_employer),
                                                                     ("Skills development levy", payslip.sdl)]:
        pdf.cell(120, 5, t(label))
        pdf.cell(60, 5, num(value), align="R", new_x="LMARGIN", new_y="NEXT")
    if payslip.medical_credit:
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Tax credits", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(120, 5, "Medical scheme fees tax credit (already deducted in PAYE above)")
        pdf.cell(60, 5, num(payslip.medical_credit), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Year to date", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for label, key in (("Gross earnings", "gross_earnings"), ("Taxable income", "taxable_income"), ("PAYE", "paye"),
                       ("UIF", "uif_employee"), ("Net pay", "net_pay")):
        pdf.cell(120, 5, label)
        pdf.cell(60, 5, num(ytd.get(key)), align="R", new_x="LMARGIN", new_y="NEXT")
    if employee.bank_account_number:
        pdf.ln(2)
        pdf.cell(0, 5, t(f"Paid into: {employee.bank_name or 'bank'} account ending {employee.bank_account_number[-4:]}"),
                 new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def remittance_pdf(db: Session, payment: Payment) -> bytes:
    company = get_company(db)
    pdf = Pdf(company)
    pdf.add_page()
    _company_block(pdf, company)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, "REMITTANCE ADVICE", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9.5)
    from zeroklip.models import Supplier

    supplier = db.get(Supplier, payment.supplier_id)
    for label, value in (("To", supplier.name), ("Payment", payment.number), ("Date", payment.pay_date.isoformat()),
                         ("Amount", fmt_amount(payment.amount, payment.currency_code)), ("Reference", payment.reference or "")):
        pdf.cell(30, 5.5, label)
        pdf.cell(0, 5.5, t(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    with pdf.table(col_widths=(60, 60, 60), text_align=("LEFT", "LEFT", "RIGHT"), line_height=5,
                   first_row_as_headings=True) as table:
        head = table.row()
        for label in ("Document", "Allocation date", "Amount paid"):
            head.cell(label)
        for item in allocations.allocations_of(db, payment):
            r = table.row()
            r.cell(t(item["other_number"]))
            r.cell(item["date"].isoformat())
            r.cell(num(item["amount"]))
    return bytes(pdf.output())


__all__ = ["document_pdf", "statement_pdf", "payslip_pdf", "remittance_pdf", "date"]
