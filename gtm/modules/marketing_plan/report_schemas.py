"""The per-motion report and the Friday review summary (Ask 20): what they hold, who they are for, and what they say. Read on the page; nothing is sent."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class ReportConfig(BaseModel):
    motion_key: str
    sections: list[str] = Field(description="The parts the report holds: verdict, owners, waiting, escalations.")
    section_labels: dict[str, str]
    recipients: list[PersonRef] = Field(description="Who it is for. Nothing is sent to them yet; this is the list the send will use once an admin switches it on.")
    updated_by: PersonRef | None
    updated_at: UtcDatetime | None


class ReportChange(BaseModel):
    sections: list[str] | None = None
    recipients: list[uuid.UUID] | None = None


class OwnerCounts(BaseModel):
    owner: PersonRef | None
    done: int
    due: int
    overdue: int


class ReportWaitingItem(BaseModel):
    id: uuid.UUID
    title: str
    owner: PersonRef | None
    approver: PersonRef | None
    waited_days: int = Field(description="Whole days since it last changed: time to approve is not recorded, so this is how long it has waited so far.")


class Escalation(BaseModel):
    id: uuid.UUID
    title: str
    owner: PersonRef | None
    days_overdue: int


class MotionSummary(BaseModel):
    motion_key: str
    motion_name: str
    verdict: str | None
    verdict_label: str | None
    verdict_reason: str | None
    verdict_due: bool
    owners: list[OwnerCounts]
    waiting: list[ReportWaitingItem]
    escalations: list[Escalation]
    sections: list[str] = Field(description="Which of these parts the motion's report holds; the Friday summary shows all.")


class FridaySummary(BaseModel):
    period_label: str
    motions: list[MotionSummary]
