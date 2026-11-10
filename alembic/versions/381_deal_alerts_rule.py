"""The deal alerts rule: off, and a dry run when it is switched on.

Revision ID: 381
Revises: 380
Create Date: 2026-11-10

One notification rule, ``deal_alerts``, to the AE daily briefing space at 07:00 Pacific. It is seeded OFF with Dry run on, so nothing posts at deploy: switching the
rule on writes the post to the send log without sending it, and a person turns Dry run off to go live. Number from Deploy.
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "381"
down_revision = "380"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    space = connection.execute(sa.text("SELECT id FROM notification_chat_spaces WHERE key = 'ae_daily_briefing'")).scalar()
    connection.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, enabled, position, filters, chat_space_id, send_email, recipients, schedule, dedupe_hours, chat_template, email_subject, email_template) "
            "SELECT :id, 'deal_alerts', 'Deal alerts', 'deal.alerts', false, 240, CAST(:filters AS jsonb), :space, false, '{}'::jsonb, CAST(:schedule AS jsonb), 0, '{post}', '', '' "
            "WHERE NOT EXISTS (SELECT 1 FROM notification_rules WHERE key = 'deal_alerts')"
        ),
        {"id": uuid.uuid4(), "filters": json.dumps({"dry_run": True}), "space": space, "schedule": json.dumps({"time": "07:00", "timezone": "America/Los_Angeles", "weekday": 0})},
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'deal_alerts')")
    op.execute("DELETE FROM notification_rules WHERE key = 'deal_alerts'")
