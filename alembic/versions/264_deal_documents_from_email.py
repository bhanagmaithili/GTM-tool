"""Deal documents from email, one row per file, archive instead of delete (spec 53.2).

Revision ID: 264
Revises: 252
Create Date: 2026-11-04

``deal_documents`` gains the file's content hash (the same file on a deal is one row), where it came from, and an archive: a
removed file is archived and can be restored, never deleted. ``offloaded_at``: an email attachment's stored copy was taken out
after 180 days (Rakesh, 4 Nov) and it opens from Gmail, through the mailbox and message in its email source. ``deal_document_sources`` lists every place a file was seen: each
email it came on (with the sender) and each upload. Existing uploads and Drive links get their upload source here, with their
hash where the bytes are stored. Email attachments already on deals come from a separate backfill run, not this migration.
"""
import hashlib
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "264"
down_revision = "252"
branch_labels = None
depends_on = None

VERSION = "v4.25-deal-docs"
_LINE = (
    "Every deal has a Documents tab with every file from the deal's emails, sent and received, with no action from you. "
    "Upload one (up to 25 MB) with the button or by dropping it on the tab. Remove only archives a file; Show archived brings it back."
)
_NOTES = {"ae": _LINE, "sdr": _LINE, "admin": _LINE}
_SIMULATIONS = {"deal-documents": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.add_column("deal_documents", sa.Column("sha256", sa.String(64), nullable=True))
    op.add_column("deal_documents", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.add_column("deal_documents", sa.Column("archived_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("deal_documents", sa.Column("archived_by_name", sa.String(255), nullable=True))
    op.add_column("deal_documents", sa.Column("offloaded_at", sa.DateTime(), nullable=True))
    bind = op.get_bind()
    for row in bind.execute(sa.text("SELECT id, data FROM deal_documents WHERE data IS NOT NULL")).all():
        bind.execute(sa.text("UPDATE deal_documents SET sha256 = :sha WHERE id = :id"), {"sha": hashlib.sha256(row.data).hexdigest(), "id": row.id})
    # Two uploads of the same file on one deal were two rows; they stay, and only the first keeps the hash, so new copies join it.
    op.execute(
        "UPDATE deal_documents d SET sha256 = NULL FROM deal_documents k "
        "WHERE d.deal_id = k.deal_id AND d.sha256 = k.sha256 AND (k.created_at, k.id) < (d.created_at, d.id)"
    )
    op.create_index("uq_deal_documents_deal_sha", "deal_documents", ["deal_id", "sha256"], unique=True, postgresql_where=sa.text("sha256 IS NOT NULL"))
    op.create_table(
        "deal_document_sources",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", UUID(as_uuid=True), sa.ForeignKey("deal_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("activity_id", UUID(as_uuid=True), sa.ForeignKey("activities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("email_message_id", sa.String(998), nullable=True),
        sa.Column("from_addr", sa.String(320), nullable=True),
        sa.Column("from_name", sa.String(255), nullable=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mailbox_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("gmail_id", sa.String(64), nullable=True),
        sa.Column("part_id", sa.String(32), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('email', 'upload', 'drive')", name="ck_deal_document_sources_kind"),
    )
    op.create_index("ix_deal_document_sources_document", "deal_document_sources", ["document_id"])
    op.create_index("uq_deal_document_sources_email", "deal_document_sources", ["document_id", "email_message_id"], unique=True, postgresql_where=sa.text("kind = 'email'"))
    op.execute(
        "INSERT INTO deal_document_sources (id, document_id, kind, filename, user_id, from_name, at) "
        "SELECT gen_random_uuid(), id, CASE WHEN source = 'drive' THEN 'drive' ELSE 'upload' END, filename, uploaded_by_id, uploaded_by_name, created_at FROM deal_documents"
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Documents on every deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("deal_document_sources")
    # Files that came only from email have no upload behind them; the table before this had no way to say where they came from.
    op.execute("DELETE FROM deal_documents WHERE source = 'email'")
    op.drop_index("uq_deal_documents_deal_sha", table_name="deal_documents")
    op.drop_column("deal_documents", "offloaded_at")
    op.drop_column("deal_documents", "archived_by_name")
    op.drop_column("deal_documents", "archived_by_id")
    op.drop_column("deal_documents", "archived_at")
    op.drop_column("deal_documents", "sha256")
