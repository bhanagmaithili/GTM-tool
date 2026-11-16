"""Partner directories and marketplaces (Marketing, fix-list #10 A10-1): the places Beacon is listed, who owns each, how far each has got, and its tracked link. Marketing only."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class DirectoryListingRecord(Base):
    """One directory or marketplace. ``listing_url`` is where our listing is (the marketing asset's address); ``destination_url`` is our page the listing should send people to, which the tracked link is made from."""

    __tablename__ = "marketing_directory_listings"
    __table_args__ = (Index("ix_directory_listings_status", "status", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    listing_url: Mapped[str | None] = mapped_column(Text)
    destination_url: Mapped[str | None] = mapped_column(Text)
    side: Mapped[str] = mapped_column(String(16), server_default="marketing")  # marketing, partnerships or both: a field only, no partner screen reads it yet
    owner_id: Mapped[uuid.UUID | None] = _user()
    status: Mapped[str] = mapped_column(String(24), server_default="not_listed")
    asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("marketing_assets.id", ondelete="SET NULL"))  # the asset that carries the tracked link's utm values
    piece_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_pieces.id", ondelete="SET NULL"))  # the content piece (kind listing) that goes through the approval chain
    notes: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_check_ok: Mapped[bool | None] = mapped_column(Boolean)
    check_failed_at: Mapped[datetime | None] = mapped_column(DateTime)  # the last time a check failed; a failed check never un-posts
    last_check_note: Mapped[str | None] = mapped_column(String(500))
    archived: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)  # "removed" rows are archived, never deleted
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DirectoryEventRecord(Base):
    """One line of a listing's history: created, changed, a piece made or linked, posted, a check passed or failed, archived."""

    __tablename__ = "marketing_directory_events"
    __table_args__ = (Index("ix_directory_events_listing", "listing_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketing_directory_listings.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(24))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
