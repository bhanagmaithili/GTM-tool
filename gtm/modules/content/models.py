"""Marketing content pieces and their comments and history (Review and send). Marketing only: no Sales or Partnerships table points here."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, func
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
    claim_ids: Mapped[list] = mapped_column(JSONB, server_default="[]")  # approved competitor claims (competitor_claims ids) it uses
    chain: Mapped[list | None] = mapped_column(JSONB)  # the approval steps copied from the setting when it was sent for review: [{label, approver_id}]
    chain_step: Mapped[int] = mapped_column(server_default="0")  # which step it is on now
    publish_state: Mapped[str] = mapped_column(String(16), server_default="none")  # the publish step: none, publishing, staged, live, failed, and edited / removed when the check finds the staging copy changed or gone (gtm.modules.content.publish)
    publish_slug: Mapped[str | None] = mapped_column(String(120))
    publish_meta_title: Mapped[str | None] = mapped_column(String(120))
    publish_meta_description: Mapped[str | None] = mapped_column(String(320))
    publish_target: Mapped[str | None] = mapped_column(String(80))  # the website section, from the admin's short list
    publish_key: Mapped[str | None] = mapped_column(String(36))  # idempotency key of the current publish attempt
    staging_url: Mapped[str | None] = mapped_column(Text)  # where the website staging copy can be looked at (a team member deploys it in Framer)
    live_url: Mapped[str | None] = mapped_column(Text)
    framer_item_id: Mapped[str | None] = mapped_column(String(120))  # the website CMS item the Publisher made (Framer); the status check asks about this one
    publish_note: Mapped[str | None] = mapped_column(Text)  # why it failed, in plain words
    publish_requested_by_id: Mapped[uuid.UUID | None] = _user()
    publish_checked_at: Mapped[datetime | None] = mapped_column(DateTime)  # when the website was last asked whether it is live
    stage: Mapped[int] = mapped_column(server_default="1")  # which approval stage it is in (only a video has a second: the script, then the final file)
    byline_id: Mapped[uuid.UUID | None] = _user()  # who a founder or leader post is written for (the byline role of its chain)
    check_verdict: Mapped[str | None] = mapped_column(String(8))  # the pipeline Checker's verdict: pass, flag or fail; empty when it said nothing, or something that is not one of those (kept in check_raw)
    check_issues: Mapped[list | None] = mapped_column(JSONB)  # what it found: [{rule, excerpt, severity}]
    check_at: Mapped[datetime | None] = mapped_column(DateTime)  # when its answer came in
    check_raw: Mapped[dict | None] = mapped_column(JSONB)  # its answer as sent, cut to a small size (gtm.modules.content_sequences.checker)
    finding_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # a Website fix made from an audit finding (mp_finding.id): one open piece per finding (gtm.modules.content.site_fix)
    cta_text: Mapped[str | None] = mapped_column(String(200))  # the call to action's words, when the author set them on the piece (else the draft's own)
    cta_route: Mapped[str | None] = mapped_column(String(500))  # where it points: an https address, a path, or a route name mapped in the Framer slot's cta_links
    editor: Mapped[str | None] = mapped_column(String(8))  # rich | plain; empty = the channel's Editor setting
    cover_file_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("content_piece_files.id", ondelete="SET NULL", use_alter=True, name="content_pieces_cover_file_id_fkey"))  # the cover image (slice E3)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ContentPieceFileRecord(Base):
    """A file on a piece (an image or a PDF), kept as bytes in Postgres. Slice E3 adds the routes; nothing writes here yet."""

    __tablename__ = "content_piece_files"
    __table_args__ = (Index("ix_content_piece_files_piece", "piece_id", "uploaded_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    piece_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_pieces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(8))  # image | pdf
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by_id: Mapped[uuid.UUID | None] = _user()
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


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
