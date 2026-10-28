"""Team knowledge: the documents Zippy works from (owner decision, 2026-10-27).

Sales enablement and the sales head add the team's documents (the Sales SOP, the BDR training
manual, the comp plan, personas, battlecards, objection handling, call scripts) so Zippy can prep
a call, debrief one, or answer with the team's own playbook instead of general advice.

- ``knowledge_sources``: one row per document: a Google Doc, Sheet or Slides link (the legacy app
  fetches it with the adding person's connected Google account and re-syncs it when it changes), an
  uploaded PDF, or pasted text. Each has a kind (a picklist), who it's for (SDRs, AEs, leadership,
  everyone) and a mode: "always" sources go into Zippy's standing brief, "lookup" ones are only
  searched. ``brief`` is that standing summary: the text itself when it's short, or a summary an
  editor asked Claude for (a paid call, on a click) or wrote by hand.
- ``knowledge_chunks``: each document cut into passages with a full-text index, which is how Zippy
  searches them. Postgres does the matching, so a search costs nothing.

Revision ID: 171
Revises: 170
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "171"
down_revision = "170"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "knowledge_sources",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("audience", postgresql.ARRAY(sa.String(16)), nullable=False, server_default="{everyone}"),
        sa.Column("mode", sa.String(8), nullable=False, server_default="lookup"),
        sa.Column("origin", sa.String(8), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("remote_id", sa.String(128)),
        sa.Column("file_name", sa.String(255)),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_hash", sa.String(64)),
        sa.Column("brief", sa.Text()),
        sa.Column("brief_hash", sa.String(64)),
        sa.Column("brief_by", sa.String(8)),
        sa.Column("status", sa.String(8), nullable=False, server_default="ready"),
        sa.Column("error", sa.Text()),
        sa.Column("remote_modified_at", sa.DateTime(timezone=True)),
        sa.Column("synced_at", sa.DateTime(timezone=True)),
        sa.Column("added_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("mode IN ('always', 'lookup')", name="ck_knowledge_sources_mode"),
        sa.CheckConstraint("origin IN ('google', 'pdf', 'text')", name="ck_knowledge_sources_origin"),
        sa.CheckConstraint("status IN ('pending', 'ready', 'error')", name="ck_knowledge_sources_status"),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("source_id", UUID, sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("heading", sa.Text()),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "search",
            postgresql.TSVECTOR(),
            sa.Computed("setweight(to_tsvector('english', coalesce(heading, '')), 'A') || setweight(to_tsvector('english', body), 'B')", persisted=True),
        ),
    )
    op.create_index("ix_knowledge_chunks_search", "knowledge_chunks", ["search"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_knowledge_chunks_search", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_sources")
