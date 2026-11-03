"""Room for one delivery status on every step, a record of every try, and What's new for when emails really go.

Revision ID: 230
Revises: 229
Create Date: 2026-11-02

New empty columns and one new empty table (spec 40.10), and one release row. Nothing already there changes. Filling them in for go-live day is a separate tool, python -m gtm.tools.go_live_catchup.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "230"
down_revision = "229"
branch_labels = None
depends_on = None

VERSION = "v4.3-send-times"
_NOTES = {
    "ae": "An approved email now says when it goes out, in your own time. It goes inside the person's working hours where they are, and never more in a day than your inbox's limit. If your Watchtower is out of date, the CRM shows you the download, and you can't approve or send emails or LinkedIn messages until you've updated.",
    "sdr": "An approved email now says when it goes out, in your own time. It goes inside the person's working hours where they are, and never more in a day than your inbox's limit. If your Watchtower is out of date, the CRM shows you the download, and you can't approve or send emails or LinkedIn messages until you've updated.",
    "admin": "Approved emails now go inside each person's own working hours, worked out from their location when no time zone is set, and each day stays inside the inbox's limit. LinkedIn sending has a minimum Watchtower version and the download link, and shows who's on which. Anyone below the minimum can't approve or send until they update.",
}


def upgrade() -> None:
    for table in ("outreach_draft", "tasks"):
        op.add_column(table, sa.Column("delivery_state", sa.String(16), nullable=True))
        op.add_column(table, sa.Column("reason_code", sa.String(40), nullable=True))
        op.add_column(table, sa.Column("reason_text", sa.Text(), nullable=True))
    op.add_column("outreach_draft", sa.Column("next_attempt_at", sa.DateTime(), nullable=True))
    op.create_table(
        "send_attempt",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("step_id", UUID(as_uuid=True), sa.ForeignKey("outreach_draft.id", ondelete="CASCADE"), nullable=True),
        sa.Column("queue_item_id", UUID(as_uuid=True), sa.ForeignKey("linkedin_send_queue.id", ondelete="CASCADE"), nullable=True),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("result", sa.String(40), nullable=False),
        sa.Column("reason_code", sa.String(40), nullable=True),
        sa.Column("reason_text", sa.Text(), nullable=True),
        sa.Column("client", sa.String(100), nullable=True),
        sa.Column("inbox_email", sa.String(320), nullable=True),
        sa.Column("linkedin_account", sa.String(255), nullable=True),
    )
    op.create_index("ix_send_attempt_step_id", "send_attempt", ["step_id"])
    op.create_index("ix_send_attempt_queue_item_id", "send_attempt", ["queue_item_id"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'When your emails really go out', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("send_attempt")
    op.drop_column("outreach_draft", "next_attempt_at")
    for table in ("outreach_draft", "tasks"):
        op.drop_column(table, "reason_text")
        op.drop_column(table, "reason_code")
        op.drop_column(table, "delivery_state")
