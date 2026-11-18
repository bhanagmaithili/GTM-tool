"""Lead chat posts as visible rules, with a chat space chosen per side (19 Nov).

Revision ID: 904
Revises: 903
Create Date: 2026-11-19

Schema: notification_rules.chat_space_by_workspace (JSONB, default {}). A side with no entry posts where it always has, so adding the column changes nothing.
Config rows only, no prospect data, nothing is sent on migrate:
  * INSERT 4 starting rules, each ON, each pointing at the space its post has always used (by that space's key, NULL if the space does not exist):
      marketing_lead_received  -> space key marketing_leads
      partner_lead_received    -> space key partner_leads
      website_lead_new         -> space key marketing_leads for Sales leads, and Partnerships leads (by_workspace.partner) -> partner_leads
      partner_lead_late_24h    -> space key partnership_leads
  * UPDATE the starting rule deal_highlights: only IF a chat space named 'Partner Briefs' exists, is on and has a webhook, partner meeting highlights default to it
    (by_workspace.partner). Otherwise the rule is untouched and they stay in Partner Leads. The space is found by name because Rakesh made it without a key.
Number and parent are placeholders; Build renumbers on assembly.
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "904"
down_revision = "903"
branch_labels = None
depends_on = None

_RULES = [
    ("marketing_lead_received", "A marketing lead was received", "lead.marketing_received", 310, "marketing_leads", None),
    ("partner_lead_received", "A partnership lead was received", "lead.partner_received", 311, "partner_leads", None),
    ("website_lead_new", "A new website lead arrived", "lead.website_new", 312, "marketing_leads", "partner_leads"),
    ("partner_lead_late_24h", "A partnership lead waited 24 hours", "lead.partner_late", 313, "partnership_leads", None),
]


def upgrade() -> None:
    op.execute("ALTER TABLE notification_rules ADD COLUMN IF NOT EXISTS chat_space_by_workspace JSONB NOT NULL DEFAULT '{}'::jsonb")
    bind = op.get_bind()
    for key, name, event, position, space_key, partner_key in _RULES:
        by_side = (
            "COALESCE((SELECT jsonb_build_object('partner', id::text) FROM notification_chat_spaces WHERE key = :partner_key LIMIT 1), '{}'::jsonb)" if partner_key else "'{}'::jsonb"
        )
        bind.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, enabled, position, filters, chat_space_id, chat_space_by_workspace, send_email, recipients, schedule, dedupe_hours, chat_template, email_subject, email_template) "
                f"SELECT :id, :key, :name, :event, true, :position, '{{}}'::jsonb, (SELECT id FROM notification_chat_spaces WHERE key = :space_key LIMIT 1), {by_side}, false, '{{}}'::jsonb, '{{}}'::jsonb, 0, '', '', '' "
                "WHERE NOT EXISTS (SELECT 1 FROM notification_rules WHERE key = :key)"
            ),
            {"id": uuid.uuid4(), "key": key, "name": name, "event": event, "position": position, "space_key": space_key, "partner_key": partner_key},
        )
    bind.execute(
        sa.text(
            "UPDATE notification_rules SET chat_space_by_workspace = jsonb_build_object('partner', briefs.id::text) "
            "FROM (SELECT id FROM notification_chat_spaces WHERE lower(trim(name)) = 'partner briefs' AND enabled AND webhook_sealed IS NOT NULL ORDER BY created_at LIMIT 1) AS briefs "
            "WHERE notification_rules.key = 'deal_highlights' AND NOT (notification_rules.chat_space_by_workspace ? 'partner')"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    for key, *_ in _RULES:
        bind.execute(sa.text("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = :key)"), {"key": key})
        bind.execute(sa.text("DELETE FROM notification_rules WHERE key = :key"), {"key": key})
    op.execute("ALTER TABLE notification_rules DROP COLUMN IF EXISTS chat_space_by_workspace")
