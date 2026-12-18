from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from zeroklip.db.base import Base, Timestamps
from zeroklip.db.types import UTCDateTime


class DataSubjectRequest(Base, Timestamps):
    """POPIA s23-s25 requests: access, correction, deletion, objection."""

    __tablename__ = "data_subject_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_type: Mapped[str] = mapped_column(String(12))  # ACCESS | CORRECTION | DELETION | OBJECTION
    subject_type: Mapped[str] = mapped_column(String(12))  # customer | supplier | employee | user | other
    subject_id: Mapped[int | None] = mapped_column(Integer)
    requester_name: Mapped[str] = mapped_column(String(200))
    requester_contact: Mapped[str | None] = mapped_column(String(200))
    received_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="OPEN")
    identity_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    response_notes: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    handled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class SecurityIncident(Base, Timestamps):
    """POPIA s22 security compromise register."""

    __tablename__ = "security_incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    discovered_at: Mapped[datetime] = mapped_column(UTCDateTime())
    description: Mapped[str] = mapped_column(Text)
    data_affected: Mapped[str | None] = mapped_column(Text)
    subjects_affected: Mapped[int | None] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(10), default="MEDIUM")
    status: Mapped[str] = mapped_column(String(12), default="OPEN")
    regulator_notified_on: Mapped[date | None] = mapped_column(Date)
    regulator_reference: Mapped[str | None] = mapped_column(String(100))
    subjects_notified_on: Mapped[date | None] = mapped_column(Date)
    remediation: Mapped[str | None] = mapped_column(Text)
    reported_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
