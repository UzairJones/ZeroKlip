"""Attachments. Permission follows the record the file belongs to (sales, purchases, payroll...)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from zeroklip.api.common import Model
from zeroklip.api.deps import Ctx, require
from zeroklip.api.routes.banking import _read_body
from zeroklip.errors import Forbidden, Invalid, NotFound
from zeroklip.models import Attachment
from zeroklip.services import attachments
from zeroklip.services.audit import record

router = APIRouter(prefix="/attachments", tags=["attachments"])


class AttachmentOut(Model):
    id: int
    entity_type: str
    entity_id: int
    filename: str
    content_type: str
    size: int
    sha256: str
    uploaded_at: datetime


def _check(ctx: Ctx, entity_type: str, entity_id: int, action: str) -> None:
    if entity_type not in attachments.ENTITIES:
        raise Invalid("Unknown record type")
    module = attachments.module_for(ctx.db, entity_type, entity_id)
    needed = f"{module}:{'read' if action == 'read' else 'write'}"
    if not ctx.can(needed):
        raise Forbidden("You do not have permission to do this")


@router.get("", response_model=list[AttachmentOut])
def list_attachments(entity_type: str, entity_id: int, ctx: Ctx = Depends(require(None))):
    _check(ctx, entity_type, entity_id, "read")
    return attachments.list_for(ctx.db, entity_type, entity_id)


@router.post("", response_model=AttachmentOut, status_code=201)
async def upload(request: Request, entity_type: str, entity_id: int,
                 filename: str = Query(min_length=1, max_length=200), ctx: Ctx = Depends(require(None))):
    _check(ctx, entity_type, entity_id, "write")
    data = await _read_body(request)
    attachment = attachments.store(ctx.db, ctx.actor, entity_type, entity_id, filename, data)
    ctx.db.commit()
    return attachment


@router.get("/{attachment_id}/download")
def download(attachment_id: int, ctx: Ctx = Depends(require(None))):
    attachment = ctx.db.get(Attachment, attachment_id)
    if attachment is None:
        raise NotFound("Attachment not found")
    _check(ctx, attachment.entity_type, attachment.entity_id, "read")
    record(ctx.db, ctx.actor, "download", attachment.entity_type, attachment.entity_id,
           f"Downloaded attachment {attachment.filename}")
    ctx.db.commit()
    return FileResponse(attachments.path_of(attachment), media_type=attachment.content_type,
                        filename=attachment.filename, content_disposition_type="attachment")


@router.delete("/{attachment_id}", status_code=204)
def delete(attachment_id: int, ctx: Ctx = Depends(require(None))):
    attachment = ctx.db.get(Attachment, attachment_id)
    if attachment is None:
        raise NotFound("Attachment not found")
    _check(ctx, attachment.entity_type, attachment.entity_id, "write")
    attachments.delete(ctx.db, ctx.actor, attachment_id)
    ctx.db.commit()


__all__ = ["router", "BaseModel"]
