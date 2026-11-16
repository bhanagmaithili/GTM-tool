"""Marketing content pieces and their comments and history (Review and send). Marketing only: no Sales or Partnerships table points here."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ContentPieceRecord(Base):
    __tablename__ = "content_pieces"
    __table_args__ = (Index("ix_content_pieces_owner", "owner_id", "status"), Index("ix_content_pieces_approver", "approver_id", "status"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(32), server_default="post")
    title: Mapped[str] = mapped_column(String(300))
    channel: Mapped[str | None] = mapped_column(String(120))
    program: Mapped[str | None] = mapped_column(String(80))
    body: Mapped[str] = mapped_column(Text, server_default="")
    link: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    author_id: Mapped[uuid.UUID | None] = _user()
    owner_id: Mapped[uuid.UUID | None] = _user()  # who it is waiting on now
    approver_id: Mapped[uuid.UUID | None] = _user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by_id: Mapped[uuid.UUID | None] = _user()
    posted_url: Mapped[str | None] = mapped_column(Text)  # filled by Mark as posted (R2)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("marketing_assets.id", ondelete="SET NULL"))  # the asset Mark as posted wrote the URL to
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))  # the customer it is about (read-only link)
    fact_ids: Mapped[list] = mapped_column(JSONB, server_default="[]")  # approved facts (client_facts ids) it uses
    chain: Mapped[list | None] = mapped_column(JSONB)  # the approval steps copied from the setting when it was sent for review: [{label, approver_id}]
    chain_step: Mapped[int] = mapped_column(server_default="0")  # which step it is on now
    publish_state: Mapped[str] = mapped_column(String(16), server_default="none")  # the publish step: none, publishing, preview_ready, promoting, live, failed (gtm.modules.content.publish)
    publish_slug: Mapped[str | None] = mapped_column(String(120))
    publish_meta_title: Mapped[str | None] = mapped_column(String(120))
    publish_meta_description: Mapped[str | None] = mapped_column(String(320))
    publish_target: Mapped[str | None] = mapped_column(String(80))  # the website section, from the admin's short list
    publish_key: Mapped[str | None] = mapped_column(String(36))  # idempotency key of the current publish attempt
    preview_url: Mapped[str | None] = mapped_column(Text)
    deployment_id: Mapped[str | None] = mapped_column(String(120))  # Framer: the deployment the preview made; Promote deploys exactly this one
    preview_hostnames: Mapped[list] = mapped_column(JSONB, server_default="[]")  # Framer: the hostnames of that preview deployment
    live_url: Mapped[str | None] = mapped_column(Text)
    publish_note: Mapped[str | None] = mapped_column(Text)  # why it failed, in plain words
    publish_requested_by_id: Mapped[uuid.UUID | None] = _user()
    promoted_by_id: Mapped[uuid.UUID | None] = _user()
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ContentPieceEventRecord(Base):
    """One line of a piece's story: created, edited, submitted, sent back, approved, or a comment."""

    __tablename__ = "content_piece_events"
    __table_args__ = (Index("ix_content_piece_events_piece", "piece_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    piece_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_pieces.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(24))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ApprovalLinkRecord(Base):
    """One single-use approval link (OFF unless an admin turns it on). The signed token carries this row's id; the token itself is never stored."""

    __tablename__ = "content_approval_links"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    piece_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_pieces.id", ondelete="CASCADE"))
    approver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
