"""The community watch list: the places the community scout reads (a subreddit, a forum, a Slack or LinkedIn group), with the topics to look for and who answers there. Marketing only."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


class CommunityWatchRecord(Base):
    __tablename__ = "community_watch"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # subreddit, forum, slack, linkedin, other
    url: Mapped[str] = mapped_column(Text)
    keywords: Mapped[str | None] = mapped_column(Text)  # topics to look for, one per line or comma separated
    answerer_role: Mapped[str | None] = mapped_column(String(24))  # a role (named_answerer, product); a chosen person wins
    answerer_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
