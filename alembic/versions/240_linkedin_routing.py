"""Routing sorted LinkedIn posts (spec 47.3): the weekly Market intel digest, and What's new with simulations for the whole of section 47.

Revision ID: 240
Revises: 239
Create Date: 2026-11-03

One table, one notification rule (to Rakesh and Raghav, Mondays), and the release row from 238 told everything that's now in it: the watch list card,
Engage on LinkedIn, Rakesh's Thought leadership list and the digest, with a simulation for each of AE and SDR, and admin.
"""
from __future__ import annotations

import json
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "240"
down_revision = "239"
branch_labels = None
depends_on = None

VERSION = "v4.3-watch-list"
_REPS = (
    "My day has a new Engage on LinkedIn list: posts by people at your accounts that are worth a comment, with the post, why it matters and what to say. "
    "When a competitor has commented on a post by someone at one of your open deals, it's tagged Deal risk and sits first. Open the profile or write the comment, then Done: "
    "Watchtower also marks it done when it sees you engage."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS + " A post by someone junior at your account comes to you alone.",
    "admin": (
        "Settings → Agents & Workflows → LinkedIn watch list: the competitor and influencer profiles Watchtower reads, at most 10 active, whose LinkedIn reads them, a switch for sorting new posts "
        "with the Intent Tracking Agent (off until you say go, as it spends Studio credits), and a history of every change. Rakesh's My day has Thought leadership (30 min): at most 15 posts, "
        "a competitor in the comments first, kept today and tomorrow. Mondays at 8:00 Pacific, Rakesh and Raghav get the Market intel digest."
    ),
}
_SIMULATIONS = {"rep-engage-on-linkedin": ["ae", "sdr"], "admin-linkedin-watch-list": ["admin"], "admin-thought-leadership": ["admin"]}
_EMAIL = """Market intel for the week of {week}

{digest}

{url}"""


def upgrade() -> None:
    op.create_table(
        "linkedin_digest",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("counts", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("body", sa.Text(), nullable=False),
    )
    op.create_index("uq_linkedin_digest_week", "linkedin_digest", ["week_start"], unique=True, postgresql_where=sa.text("NOT is_test"))
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, enabled, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'market_intel', 'Weekly market intel digest', 'linkedin.market_intel', 150, true, true, CAST(:recipients AS jsonb), CAST('{}' AS jsonb), 0, 'Market intel: week of {week}', :template) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"emails": ["rakesh@beacon.li", "raghav@beacon.li"]}), "template": _EMAIL},
    )
    bind.execute(
        sa.text(
            "UPDATE release SET title = 'LinkedIn engagement signals', notes_by_persona = CAST(:notes AS jsonb), simulation_ids = CAST(:ids AS jsonb), simulation_personas = CAST(:personas AS jsonb) WHERE version = :version"
        ),
        {"notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS), "version": VERSION},
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'market_intel')")
    op.execute("DELETE FROM notification_rules WHERE key = 'market_intel'")
    op.drop_index("uq_linkedin_digest_week", table_name="linkedin_digest")
    op.drop_table("linkedin_digest")
