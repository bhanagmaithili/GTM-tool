"""The employee share kit: approved content staff can copy and share, each with their own tracked link, and who clicked Copy or I shared it. Marketing writes; everyone reads."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ShareKitItemRecord(Base):
    __tablename__ = "share_kit_items"
    __table_args__ = (Index("ix_share_kit_items_status", "status", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    piece_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_pieces.id", ondelete="SET NULL"))  # the approved piece it came from
    title: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, server_default="")  # what staff copy
    link: Mapped[str | None] = mapped_column(Text)  # the address before anyone's tracking is added
    campaign: Mapped[str | None] = mapped_column(String(120))  # utm_campaign; made from the title when empty
    status: Mapped[str] = mapped_column(String(12), server_default="live")  # live | archived
    chat_posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    chat_posted_by_id: Mapped[uuid.UUID | None] = _user()
    chat_space_name: Mapped[str | None] = mapped_column(String(200))
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ShareClickRecord(Base):
    """One Copy or one I shared it. The team is kept as it was when the person clicked."""

    __tablename__ = "share_kit_clicks"
    __table_args__ = (Index("ix_share_kit_clicks_item", "item_id", "kind", "team"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("share_kit_items.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = _user()
    team: Mapped[str] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(8))  # copy | shared
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
