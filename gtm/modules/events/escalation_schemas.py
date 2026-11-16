"""The overdue-item escalation settings as the API shows and takes them."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class EscalationSide(BaseModel):
    first: list[uuid.UUID] = Field(
        default_factory=list, description="Told first, once the item has been overdue the first step's days."
    )
    last: list[uuid.UUID] = Field(
        default_factory=list, description="Told last, once the item has been overdue the last step's days."
    )


class EscalationView(BaseModel):
    """Who is told about an overdue event item: the settings of the ``checklist_overdue`` alert. Days count after the due date and are shared by both sides."""

    alert_enabled: bool = Field(
        description="Whether the alert is ON. Read only here: the switch is in Settings > Alerts."
    )
    owner_after_days: int
    first_after_days: int
    last_after_days: int
    marketing: EscalationSide
    sales: EscalationSide
    updated_at: UtcDatetime | None = None


class EscalationChange(BaseModel):
    owner_after_days: int = Field(ge=0, le=60)
    first_after_days: int = Field(ge=1, le=90)
    last_after_days: int = Field(ge=1, le=180)
    marketing: EscalationSide
    sales: EscalationSide
