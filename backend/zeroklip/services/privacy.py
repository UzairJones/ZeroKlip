"""POPIA tools: subject access exports, retention checks and anonymisation.

Financial records must be kept for the statutory periods (Tax Administration Act
s29: five years from the return; Companies Act s24: seven years), so personal
information is anonymised - not deleted - and only once the company's retention
period has passed since the last activity. Amounts and document numbers stay.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from zeroklip.db.types import utcnow
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import Customer, Document, Employee, Payment, PayrollRun, Payslip, Supplier, User
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company

SUBJECT_TYPES = ("customer", "supplier", "employee", "user")


def _subject(db: Session, subject_type: str, subject_id: int):
    model = {"customer": Customer, "supplier": Supplier, "employee": Employee, "user": User}.get(subject_type)
    if model is None:
        raise Invalid(f"Subject type must be one of {', '.join(SUBJECT_TYPES)}")
    subject = db.get(model, subject_id)
    if subject is None:
        raise NotFound("Record not found")
    return subject


def last_activity(db: Session, subject_type: str, subject) -> date | None:
    dates: list[date | None] = []
    if subject_type in ("customer", "supplier"):
        doc_col = Document.customer_id if subject_type == "customer" else Document.supplier_id
        pay_col = Payment.customer_id if subject_type == "customer" else Payment.supplier_id
        dates.append(db.execute(select(func.max(Document.doc_date)).where(doc_col == subject.id)).scalar())
        dates.append(db.execute(select(func.max(Payment.pay_date)).where(pay_col == subject.id)).scalar())
    elif subject_type == "employee":
        dates.append(subject.termination_date)
        run = db.execute(select(PayrollRun).join(Payslip).where(Payslip.employee_id == subject.id)
                         .order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc()).limit(1)).scalar_one_or_none()
        if run:
            dates.append(run.pay_date)
        if subject.is_active and not subject.termination_date:
            dates.append(date.today())
    elif subject_type == "user":
        if subject.last_login_at:
            dates.append(subject.last_login_at.date())
    known = [d for d in dates if d]
    return max(known) if known else None


def retention_status(db: Session, subject_type: str, subject) -> dict:
    years = get_company(db).retention_years
    last = last_activity(db, subject_type, subject)
    until = None
    if last:
        try:
            until = last.replace(year=last.year + years)
        except ValueError:
            until = date(last.year + years, 2, 28)
    eligible = until is None or until < date.today()
    if subject_type == "employee" and subject.is_active:
        eligible = False
    return {"last_activity": last, "retain_until": until, "eligible": eligible, "retention_years": years,
            "anonymised": bool(getattr(subject, "anonymized_at", None))}


def export_subject(db: Session, actor: Actor, subject_type: str, subject_id: int) -> dict:
    """Everything held about one person or organisation (POPIA s23 access request)."""
    subject = _subject(db, subject_type, subject_id)
    company = get_company(db)
    data: dict = {"responsible_party": company.legal_name, "exported_at": utcnow().isoformat(),
                  "subject_type": subject_type}
    if subject_type in ("customer", "supplier"):
        fields = ["code", "name", "contact_person", "email", "phone", "vat_number", "registration_number",
                  "address", "city", "postal_code", "country", "currency_code", "payment_terms_days", "notes"]
        if subject_type == "supplier":
            fields += ["bank_name", "branch_code", "bank_account_number", "bank_account_type"]
        data["personal_information"] = {f: getattr(subject, f) for f in fields}
        doc_col = Document.customer_id if subject_type == "customer" else Document.supplier_id
        pay_col = Payment.customer_id if subject_type == "customer" else Payment.supplier_id
        data["documents"] = [{"type": d.doc_type, "number": d.number, "date": d.doc_date.isoformat(),
                              "total": str(d.total), "currency": d.currency_code, "status": d.status}
                             for d in db.execute(select(Document).where(doc_col == subject.id)).scalars()]
        data["payments"] = [{"type": p.kind, "number": p.number, "date": p.pay_date.isoformat(),
                             "amount": str(p.amount), "currency": p.currency_code, "status": p.status}
                            for p in db.execute(select(Payment).where(pay_col == subject.id)).scalars()]
    elif subject_type == "employee":
        fields = ["employee_number", "first_name", "last_name", "id_number", "passport_number", "date_of_birth",
                  "tax_number", "email", "phone", "address", "job_title", "department", "start_date",
                  "termination_date", "basic_salary", "bank_name", "branch_code", "bank_account_number",
                  "bank_account_type", "medical_aid_members"]
        data["personal_information"] = {f: _plain(getattr(subject, f)) for f in fields}
        data["payslips"] = []
        for payslip in db.execute(select(Payslip).where(Payslip.employee_id == subject.id)).scalars():
            run = db.get(PayrollRun, payslip.run_id)
            data["payslips"].append({"period": f"{run.period_year}-{run.period_month:02d}",
                                     "gross": str(payslip.gross_earnings), "paye": str(payslip.paye),
                                     "uif": str(payslip.uif_employee), "net_pay": str(payslip.net_pay)})
    else:
        data["personal_information"] = {"email": subject.email, "full_name": subject.full_name, "role": subject.role,
                                        "last_login_at": _plain(subject.last_login_at)}
    data["retention"] = {k: _plain(v) for k, v in retention_status(db, subject_type, subject).items()}
    record(db, actor, "export", subject_type, subject.id, f"Exported personal information ({subject_type})")
    return data


def _plain(value):
    if isinstance(value, (date, Decimal)):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def anonymise(db: Session, actor: Actor, subject_type: str, subject_id: int, reason: str) -> dict:
    if len((reason or "").strip()) < 10:
        raise Invalid("Record why the information is being anonymised (at least 10 characters)")
    subject = _subject(db, subject_type, subject_id)
    status = retention_status(db, subject_type, subject)
    if status["anonymised"]:
        raise Conflict("Already anonymised")
    if not status["eligible"]:
        raise Conflict(f"The records must be kept until {status['retain_until']} (retention period of "
                       f"{status['retention_years']} years after the last activity). Restrict processing instead.")
    if subject_type in ("customer", "supplier"):
        label = f"Anonymised {subject_type} {subject.code}"
        for field in ("contact_person", "email", "phone", "vat_number", "registration_number", "address", "city",
                      "postal_code", "notes"):
            setattr(subject, field, None)
        if subject_type == "supplier":
            for field in ("bank_name", "branch_code", "bank_account_number", "bank_account_type"):
                setattr(subject, field, None)
        subject.name = label
        subject.is_active = False
        subject.anonymized_at = utcnow()
        doc_col = Document.customer_id if subject_type == "customer" else Document.supplier_id
        for doc in db.execute(select(Document).where(doc_col == subject.id)).scalars():
            doc.party_name, doc.party_address, doc.party_vat_number = label, None, None
    elif subject_type == "employee":
        for field in ("id_number", "passport_number", "tax_number", "email", "phone", "address", "date_of_birth",
                      "bank_name", "branch_code", "bank_account_number", "bank_account_type"):
            setattr(subject, field, None)
        subject.first_name = "Former"
        subject.last_name = f"employee {subject.employee_number}"
        subject.is_active = False
        subject.anonymized_at = utcnow()
    else:
        if subject.id == actor.user_id:
            raise Conflict("You cannot anonymise your own account")
        subject.email = f"removed-user-{subject.id}@invalid"
        subject.full_name = "Removed user"
        subject.is_active = False
        subject.mfa_secret = None
        subject.session_epoch += 1
    record(db, actor, "anonymise", subject_type, subject.id, f"Anonymised {subject_type} record", {"reason": reason})
    return {"anonymised": True}


def retention_report(db: Session) -> list[dict]:
    rows = []
    for subject_type, model, name in (("customer", Customer, lambda s: s.name), ("supplier", Supplier, lambda s: s.name),
                                      ("employee", Employee, lambda s: s.full_name)):
        for subject in db.execute(select(model)).scalars():
            if getattr(subject, "anonymized_at", None):
                continue
            status = retention_status(db, subject_type, subject)
            if subject_type != "employee" and subject.is_active:
                continue
            rows.append({"subject_type": subject_type, "id": subject.id, "name": name(subject), **status})
    rows.sort(key=lambda r: (not r["eligible"], r["retain_until"] or date.min))
    return rows
