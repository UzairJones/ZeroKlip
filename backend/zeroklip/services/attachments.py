"""Source documents attached to records (supplier tax invoices, receipts, contracts...).

The file type is decided from the file's own first bytes, not from the name or
the browser's claim. Files are stored under random names outside any web root
and served only as downloads. Attachments on posted records cannot be deleted:
SARS requires the source documents to be kept.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.config import get_settings
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import (
    Attachment,
    CashbookEntry,
    Customer,
    DataSubjectRequest,
    Document,
    Employee,
    FixedAsset,
    JournalEntry,
    Loan,
    Payment,
    PayrollRun,
    SecurityIncident,
    Supplier,
    VatReturn,
)
from zeroklip.services.audit import Actor, record

ENTITIES = {
    "document": (Document, None), "payment": (Payment, None), "cashbook": (CashbookEntry, "banking"),
    "journal": (JournalEntry, "ledger"), "asset": (FixedAsset, "assets"), "loan": (Loan, "loans"),
    "employee": (Employee, "payroll"), "customer": (Customer, "sales"), "supplier": (Supplier, "purchases"),
    "vat_return": (VatReturn, "tax"), "payroll_run": (PayrollRun, "payroll"), "incident": (SecurityIncident, "privacy"),
    "request": (DataSubjectRequest, "privacy"),
}
TYPES = {
    "application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
    "text/csv": ".csv", "text/plain": ".txt",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}


def module_for(db: Session, entity_type: str, entity_id: int) -> str:
    model, module = ENTITIES[entity_type]
    if module:
        return module
    obj = db.get(model, entity_id)
    if obj is None:
        raise NotFound("Record not found")
    if isinstance(obj, Document):
        return "sales" if obj.customer_id else "purchases"
    return "sales" if obj.customer_id else "purchases"


def sniff(data: bytes, filename: str) -> str:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"PK\x03\x04"):
        lower = filename.lower()
        if lower.endswith(".xlsx"):
            return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if lower.endswith(".docx"):
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        raise Invalid("ZIP files are not accepted (only .xlsx and .docx)")
    if b"\x00" not in data[:4096]:
        try:
            data[:65536].decode("utf-8")
        except UnicodeDecodeError:
            raise Invalid("Accepted: PDF, PNG, JPEG, WEBP, CSV, TXT, XLSX, DOCX") from None
        return "text/csv" if filename.lower().endswith(".csv") else "text/plain"
    raise Invalid("Accepted: PDF, PNG, JPEG, WEBP, CSV, TXT, XLSX, DOCX")


def clean_filename(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^\w.\- ()]", "_", name).strip(" .")
    return (name or "file")[:150]


def store(db: Session, actor: Actor, entity_type: str, entity_id: int, filename: str, data: bytes) -> Attachment:
    if entity_type not in ENTITIES:
        raise Invalid("Unknown record type")
    model, _module = ENTITIES[entity_type]
    if db.get(model, entity_id) is None:
        raise NotFound("Record not found")
    settings = get_settings()
    if not data:
        raise Invalid("The file is empty")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise Invalid(f"Files can be at most {settings.max_upload_mb} MB")
    filename = clean_filename(filename)
    content_type = sniff(data, filename)
    if not filename.lower().endswith(TYPES[content_type]) and not (content_type == "image/jpeg" and filename.lower().endswith(".jpeg")):
        filename = f"{filename}{TYPES[content_type]}"
    storage_name = secrets.token_hex(16) + TYPES[content_type]
    folder = settings.attachments_dir
    folder.mkdir(parents=True, exist_ok=True)
    (folder / storage_name).write_bytes(data)
    attachment = Attachment(entity_type=entity_type, entity_id=entity_id, filename=filename,
                            content_type=content_type, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                            storage_name=storage_name, uploaded_by_id=actor.user_id)
    db.add(attachment)
    db.flush()
    record(db, actor, "attach", entity_type, entity_id, f"Attached {filename} ({len(data)} bytes)",
           {"attachment_id": attachment.id, "sha256": attachment.sha256})
    return attachment


def path_of(attachment: Attachment) -> Path:
    path = get_settings().attachments_dir / attachment.storage_name
    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z]{3,4}", attachment.storage_name) or not path.is_file():
        raise NotFound("The file is missing from storage")
    return path


def list_for(db: Session, entity_type: str, entity_id: int) -> list[Attachment]:
    return db.execute(select(Attachment).where(Attachment.entity_type == entity_type,
                                               Attachment.entity_id == entity_id).order_by(Attachment.id)).scalars().all()


def delete(db: Session, actor: Actor, attachment_id: int) -> None:
    attachment = db.get(Attachment, attachment_id)
    if attachment is None:
        raise NotFound("Attachment not found")
    model, _ = ENTITIES[attachment.entity_type]
    owner = db.get(model, attachment.entity_id)
    if owner is not None and getattr(owner, "status", "DRAFT") not in ("DRAFT", "OPEN", "IN_PROGRESS", None):
        raise Conflict("This record is posted: its source documents must be kept")
    try:
        path_of(attachment).unlink()
    except NotFound:
        pass
    record(db, actor, "delete", "attachment", attachment.id, f"Deleted attachment {attachment.filename}")
    db.delete(attachment)
