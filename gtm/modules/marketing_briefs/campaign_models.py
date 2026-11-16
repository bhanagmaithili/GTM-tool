"""The campaign record (migration 618): a goal, a budget cap and one tracked link, that briefs and assets belong to."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class CampaignRecord(Base):
    __tablename__ = "marketing_campaigns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    campaign_key: Mapped[str] = mapped_column(String(120), unique=True)
    goal: Mapped[str | None] = mapped_column(Text)
    budget_cap: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(40), default="planned", server_default="planned")
    landing_url: Mapped[str | None] = mapped_column(Text)
    utm_source: Mapped[str | None] = mapped_column(String(200))
    utm_medium: Mapped[str | None] = mapped_column(String(200))
    # Paid media (B16-1, C27-1, B15-1): the program (P5 is the persona ads), who the ads are shown to, and where the campaign lives on the ad platform.
    program: Mapped[str | None] = mapped_column(String(40))
    audience_source: Mapped[str | None] = mapped_column(String(120))  # a short tag: where the audience comes from (Recotap Tier 1 list, site visitors, a CSV)
    audience_rule: Mapped[str | None] = mapped_column(Text)  # the rule that picks it, in words
    audience_size: Mapped[int | None] = mapped_column(Integer)
    ad_platform: Mapped[str | None] = mapped_column(String(16))  # linkedin | google | reddit
    ad_account_id: Mapped[str | None] = mapped_column(String(60))
    ad_external_id: Mapped[str | None] = mapped_column(String(80))  # the platform's own id once a draft exists there
    ad_status: Mapped[str | None] = mapped_column(String(16))  # draft | paused | active, as last read back from the platform
    ad_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
