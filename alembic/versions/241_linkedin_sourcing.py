"""LinkedIn posts at companies we don't know go to the Sourcing 3 workflow (spec 47.4).

Revision ID: 241
Revises: 240
Create Date: 2026-11-03

A table of what was sent (the daily cap and the once-in-90-days rule count it), two columns on the post, and the sourcing.signals slot with its workflow's ID. The slot has no
webhook, so nothing is sent until Rakesh pastes it in Settings → Agents & Workflows.
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "241"
down_revision = "240"
branch_labels = None
depends_on = None


_ANNIE = (
    "Accounts found from LinkedIn posts reach Account Research like any other, with a Why now line first in Latest signals that names the person and what they did. "
    "When you approve one and it has an owner, the post that found it becomes their first thing to engage on in My day."
)


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE release SET notes_by_persona = notes_by_persona || CAST(:note AS jsonb) WHERE version = 'v4.3-watch-list'"), {"note": json.dumps({"annie": _ANNIE})}
    )
    op.create_table(
        "post_sourcing_send",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("post_ref", UUID(as_uuid=True), sa.ForeignKey("linkedin_post.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_post_sourcing_send_domain", "post_sourcing_send", ["domain", "sent_at"])
    op.add_column("linkedin_post", sa.Column("sourcing_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_post", sa.Column("sourcing_note", sa.String(16), nullable=True))
    op.execute(
        sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule, max_run_minutes) VALUES ('sourcing.signals', 'workflow', '6ae977133b3f545cf6896ff5', true, '', 120) ON CONFLICT (key) DO NOTHING")
    )


def downgrade() -> None:
    op.execute("UPDATE release SET notes_by_persona = notes_by_persona - 'annie' WHERE version = 'v4.3-watch-list'")
    op.execute("DELETE FROM studio_job_slots WHERE key = 'sourcing.signals'")
    op.drop_column("linkedin_post", "sourcing_note")
    op.drop_column("linkedin_post", "sourcing_at")
    op.drop_index("ix_post_sourcing_send_domain", table_name="post_sourcing_send")
    op.drop_table("post_sourcing_send")
