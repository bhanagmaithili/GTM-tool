"""What a save of Settings > Outreach changes (gtm.modules.outreach.settings.save)."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class OutreachSettingsChange(BaseModel):
    """What a save changes: only the fields sent are stored, so a value nobody edited (a cap, the ramp) is never written or
    pinned to today's default. Each has OutreachSettings' own limits."""

    domains: list[str] | None = Field(None, max_length=50)
    warmed_domains: list[str] | None = Field(None, max_length=50)
    default_sequence_id: uuid.UUID | None = None
    ps_line: str | None = Field(None, max_length=500)
    window_start: str | None = None
    window_end: str | None = None
    inbox_cap: int | None = Field(None, ge=1, le=200)
    ramp_week_1: int | None = Field(None, ge=1, le=200)
    ramp_week_2: int | None = Field(None, ge=1, le=200)
    bounce_pause_rate: float | None = Field(None, gt=0, le=1)
    bounce_min_sends: int | None = Field(None, ge=10, le=200)
    new_per_day: int | None = Field(None, ge=0, le=500)
    send_now_outside_hours: bool | None = None
    email_checks_per_day: int | None = Field(None, ge=0, le=500)
    late_stages: list[str] | None = None
    alias_mailbox_cap: int | None = Field(None, ge=1, le=500)
    aliases_in_partnerships: bool | None = None
