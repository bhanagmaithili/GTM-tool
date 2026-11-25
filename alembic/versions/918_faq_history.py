"""FAQ history: where a suggestion came from and who decided it, and a FAQ's own record of how it was approved; an ignored suggestion keeps its words.

Revision ID: 918
Revises: 917
Create Date: 2026-11-25

Schema only, additive, reversible, no backfill:
  * faq_suggestion.source_at: when the email or call it came from happened (null for older ones and ones a person asked for).
  * faq_suggestion.decided_by_id: who accepted, merged or ignored it.
  * faq.provenance: jsonb list, one entry per time a suggestion was accepted into it or merged into it (kind, source date, suggested, decided, by).
Downgrade drops the three columns.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "918"
down_revision = "917"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("faq_suggestion", sa.Column("source_at", sa.DateTime()))
    op.add_column("faq_suggestion", sa.Column("decided_by_id", postgresql.UUID(as_uuid=True)))
    op.add_column("faq", sa.Column("provenance", postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("faq", "provenance")
    op.drop_column("faq_suggestion", "decided_by_id")
    op.drop_column("faq_suggestion", "source_at")
