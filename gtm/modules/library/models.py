"""The Data room's items: the classic ``data_room_items`` table, with what migration 164 added."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LibraryItemRecord(Base):
    __tablename__ = "data_room_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    # The link as people pasted it; the classic app called it the embed URL.
    url: Mapped[str] = mapped_column("embed_url", Text)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    stages: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    internal: Mapped[bool] = mapped_column(Boolean, default=False)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who sees it: 'sales', 'partner' or 'shared' (migration 526). A motion decides the side; see library/scope.py.
    scope: Mapped[str] = mapped_column(String(8), default="sales", server_default="sales")
    motion: Mapped[str | None] = mapped_column(String(8))
    # 'drive' for items the Partnerships folder sync made; null for links people pasted.
    source: Mapped[str | None] = mapped_column(String(16))
    drive_file_id: Mapped[str | None] = mapped_column(Text)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    # Naive UTC, as the classic app writes them.
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
