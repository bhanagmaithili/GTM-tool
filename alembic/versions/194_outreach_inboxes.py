"""Campaign email through reps' outreach inboxes (spec section 22): the inboxes, what each draft needs to go, and who hears about trouble.

``sent_today`` and ``sent_today_manual`` are for the day in ``counted_on``, so they start again without a job to reset them.
``outreach_inbox_connect`` holds a connect that's under way: one row per click, gone once used, so a consent link only works once.

Revision ID: 194
Revises: 193
Create Date: 2026-10-31
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "194"
down_revision = "193"
branch_labels = None
depends_on = None

PAUSED_EMAIL = """{inbox} has stopped sending campaign email.
Why: {reason}
Rep: {rep}
Only an admin can resume it: {url}"""

SHORT_EMAIL = """{waiting} people are waiting to start a campaign, because your outreach inboxes are full today.
Inboxes that can send: {active}
Room in a day: {capacity}
They start on their own as room opens: {url}"""

RULES = (
    {"key": "inbox_paused", "name": "Outreach inbox paused", "event": "outreach.inbox_paused", "position": 140, "schedule": {}, "dedupe_hours": 0, "email_subject": "Outreach inbox paused: {inbox}", "email_template": PAUSED_EMAIL},
    {"key": "capacity_short", "name": "Campaign capacity short", "event": "outreach.capacity_short", "position": 150, "schedule": {"time": "09:00", "timezone": "America/Los_Angeles"}, "dedupe_hours": 0, "email_subject": "{waiting} people waiting for room in your inboxes", "email_template": SHORT_EMAIL},
)  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "outreach_inbox",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("oauth_refresh_token", sa.Text(), nullable=True),
        sa.Column("oauth_access_token", sa.Text(), nullable=True),
        sa.Column("oauth_access_expires_at", sa.DateTime(), nullable=True),
        sa.Column("scopes", JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(12), nullable=False, server_default="warming"),
        sa.Column("warmup_started_at", sa.DateTime(), nullable=False),
        sa.Column("warmup_waived_at", sa.DateTime(), nullable=True),
        sa.Column("warmup_waived_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("daily_cap", sa.Integer(), nullable=True),
        sa.Column("sent_today", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_today_manual", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("counted_on", sa.Date(), nullable=True),
        sa.Column("sent_7d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bounces_7d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("health_from", sa.DateTime(), nullable=True),
        sa.Column("next_send_at", sa.DateTime(), nullable=True),
        sa.Column("paused_reason", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("signature", sa.Text(), nullable=True),
        sa.Column("history_id", sa.String(32), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_outreach_inbox_email", "outreach_inbox", [sa.text("lower(email)")], unique=True)
    op.create_index("ix_outreach_inbox_user", "outreach_inbox", ["user_id"])
    op.create_table(
        "outreach_inbox_connect",
        sa.Column("state_digest", sa.String(64), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("browser_digest", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    for column in (
        sa.Column("rfc_message_id", sa.String(998), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("send_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bounced_at", sa.DateTime(), nullable=True),
        sa.Column("manual_opened_at", sa.DateTime(), nullable=True),
        sa.Column("capacity_wait", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("send_note", sa.Text(), nullable=True),
    ):
        op.add_column("outreach_draft", column)
    op.create_foreign_key("fk_outreach_draft_inbox", "outreach_draft", "outreach_inbox", ["outreach_inbox_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_outreach_draft_inbox_due", "outreach_draft", ["outreach_inbox_id", "scheduled_for"], postgresql_where=sa.text("status = 'scheduled'"))
    op.create_index("ix_outreach_draft_thread", "outreach_draft", ["gmail_thread_id"], postgresql_where=sa.text("gmail_thread_id IS NOT NULL"))
    op.create_index("ix_outreach_draft_inbox_sent", "outreach_draft", ["outreach_inbox_id", "sent_at"], postgresql_where=sa.text("sent_at IS NOT NULL"))

    connection = op.get_bind()
    for rule in RULES:
        # The spec names who else hears when an inbox pauses. Settings → Notifications can change it.
        recipients = {"owner": True, **({"emails": ["rakesh@beacon.li"]} if rule["key"] == "inbox_paused" else {})}
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
                "VALUES (:id, :key, :name, :event, :position, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), :dedupe_hours, :email_subject, :email_template)"
            ),
            {**rule, "id": uuid.uuid4(), "recipients": json.dumps(recipients), "schedule": json.dumps(rule["schedule"])},
        )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key IN ('inbox_paused', 'capacity_short'))")
    op.execute("DELETE FROM notification_rules WHERE key IN ('inbox_paused', 'capacity_short')")
    op.drop_index("ix_outreach_draft_inbox_sent", table_name="outreach_draft")
    op.drop_index("ix_outreach_draft_thread", table_name="outreach_draft")
    op.drop_index("ix_outreach_draft_inbox_due", table_name="outreach_draft")
    op.drop_constraint("fk_outreach_draft_inbox", "outreach_draft", type_="foreignkey")
    for name in ("send_note", "capacity_wait", "manual_opened_at", "bounced_at", "send_attempts", "claimed_at", "rfc_message_id"):
        op.drop_column("outreach_draft", name)
    op.drop_table("outreach_inbox_connect")
    op.drop_index("ix_outreach_inbox_user", table_name="outreach_inbox")
    op.drop_index("ix_outreach_inbox_email", table_name="outreach_inbox")
    op.drop_table("outreach_inbox")
