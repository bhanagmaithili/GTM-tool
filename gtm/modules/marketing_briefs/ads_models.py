"""Paid media (migration 748): the Ad copy pieces a campaign carries, and the log of every step taken toward an ad platform. Nothing here reaches a platform: the client behind it is a stand-in until LinkedIn approves access."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class CampaignPieceRecord(Base):
    """An Ad copy piece (content_pieces, kind ad_copy) linked to a campaign."""

    __tablename__ = "marketing_campaign_pieces"
    __table_args__ = (UniqueConstraint("campaign_id", "piece_id", name="uq_marketing_campaign_pieces"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("marketing_campaigns.id", ondelete="CASCADE"))
    piece_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("content_pieces.id", ondelete="CASCADE"))
    linked_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdActionRecord(Base):
    """One step toward an ad platform: make a draft campaign (create_draft), or write an approved budget cap (budget_cap) after a person confirms."""

    __tablename__ = "marketing_ad_actions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(20))  # create_draft | budget_cap
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("marketing_campaigns.id", ondelete="CASCADE"))
    budget_move_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("marketing_budget_moves.id", ondelete="SET NULL"))
    new_cap: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    state: Mapped[str] = mapped_column(String(16))  # requested | done | failed | cancelled   (a budget cap waits at requested until a person confirms)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # what was sent to the client
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # what it answered
    note: Mapped[str | None] = mapped_column(Text)  # why it failed or was refused, in plain words
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
