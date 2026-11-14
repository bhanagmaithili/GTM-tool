"""What's new: a campaign funnel row opens by channel, then by rep; Sent counts every touch, calls too (Rakesh, 15 Nov).

Revision ID: 509
Revises: 507 (508 once claude/no-email-check-cap has landed)
Create Date: 2026-11-15

No schema change: a What's new row only. Number and parent are Build's to set in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "509"
down_revision = "507"  # Build: 508 once the no-email-check-cap migration has landed
branch_labels = None
depends_on = None

VERSION = "v5.21-channels"
_ADMIN = (
    "On Sales analytics, Campaigns, every row now has a small arrow. Open it to see that row by channel: Email, Call, LinkedIn connect, LinkedIn message, and WhatsApp, iMessage or "
    "Video pitch when they are used. Open a channel to see each rep. The lines always add up to the row above, and anything with no channel or rep shows as Not recorded. "
    "Sent now counts every touch of the campaign, calls included, and LinkedIn steps a rep did by hand once they are ticked done, so Sent is higher than before and the Calls column is gone. "
    "The Call line says how many connected, and the LinkedIn connect line says how many requests were accepted and how many are still pending. "
    "Click any number for the people behind it. Expand all opens every row at once, and the page link keeps what you opened."
)
# Reps can't open this tab today; their note comes with "Your outreach" on My numbers (My Day's item).
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-funnel-channels": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Open a campaign row by channel, then by rep', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
