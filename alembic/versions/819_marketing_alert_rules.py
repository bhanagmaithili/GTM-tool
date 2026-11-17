"""Marketing alert rules, seeded off, and What's new (17 Nov).

Revision ID: 819
Revises: 817
Create Date: 2026-11-17

Two notification rules (audit findings, content backlog running low; the content-staged event already exists on main and its rule is made by an admin). All OFF, with no chat space and nobody named to email (an email rule with no recipients sends to no one; the switch is what turns it on, and a test goes only to whoever pressed it): nothing is sent until an admin
switches one on and picks where it goes. No schema change. Number and parent are placeholders; Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "819"
down_revision = "817"
branch_labels = None
depends_on = None

VERSION = "v5.70-mktalerts"
_ADMIN = "Settings > Notifications now lists two Marketing alerts: findings from a scheduled audit, and the content backlog running low. Both are off. Switch one on and pick the chat space it posts to; nothing is sent until you do."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-marketing-alerts": ["admin"]}
_RULES = [
    ("audit_findings", "An audit posted findings", "audit.findings", 301, "{audit} found {count} thing(s) for {owner}:\n{findings}\n{url}"),
    ("content_backlog_low", "The content backlog is running low", "content.backlog_low", 302, "Only {left} approved piece(s) are ready to publish, about {days} days of content (floor {floor}).\n{url}"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for key, name, event, position, template in _RULES:
        weekly = event == "content.backlog_low"
        bind.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, enabled, position, filters, chat_space_id, send_email, recipients, schedule, dedupe_hours, chat_template, email_subject, email_template) "
                "SELECT :id, :key, :name, :event, false, :position, '{}'::jsonb, NULL, true, '{}'::jsonb, CAST(:schedule AS jsonb), 0, :template, :name, :template "
                "WHERE NOT EXISTS (SELECT 1 FROM notification_rules WHERE key = :key)"
            ),
            {"id": uuid.uuid4(), "key": key, "name": name, "event": event, "position": position, "template": template, "schedule": json.dumps({"time": "09:00", "timezone": "Asia/Kolkata", "weekday": 0} if weekly else {})},
        )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing alerts in Notifications', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for key, *_ in _RULES:
        bind.execute(sa.text("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = :key)"), {"key": key})
        bind.execute(sa.text("DELETE FROM notification_rules WHERE key = :key"), {"key": key})
