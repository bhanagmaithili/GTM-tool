"""What's new: the Tools sidebar group, and My numbers' LinkedIn tiles and outreach funnel (14 Nov).

Revision ID: 508
Revises: 507
Create Date: 2026-11-14

No schema change: two What's new rows only. Number and parent are placeholders for Build to renumber on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "508"
down_revision = "507"
branch_labels = None
depends_on = None

_TOOLS = ("v5.23-tools", "Data room, Pricing", {
    "ae": "Data room and Pricing now live under Tools in the sidebar, between Engage and Insights. Engage keeps Review & send, Sequences and Marketing inbound.",
    "sdr": "Data room and Pricing now live under Tools in the sidebar, between Engage and Insights. Engage keeps Review & send, Sequences and Marketing inbound.",
    "admin": "Data room and Pricing now live under Tools in the sidebar, between Engage and Insights. Engage keeps Review & send, Sequences and Marketing inbound.",
}, ["rep-tools-group"])
_NUMBERS = ("v5.23-mynumbers", "My numbers: LinkedIn", {
    "ae": "My numbers now shows LinkedIn connection requests you sent (with how many were accepted) and LinkedIn messages, and a Your outreach funnel for your own campaigns: sent, replies, positive, negative and meetings, by step and channel. The list of held meetings to mark as an ROI review is gone from your quota card; the ROI review count stays, and you can still mark a meeting's Type on the meeting itself.",
    "sdr": "My numbers now shows LinkedIn connection requests you sent (with how many were accepted) and LinkedIn messages, and a Your outreach funnel for your own campaigns: sent, replies, positive, negative and meetings, by step and channel.",
    "admin": "The team Activity tab has two new columns, LinkedIn connects and LinkedIn messages, matching the new tiles on each rep's My numbers. My numbers also has a Your outreach funnel, and the held-meetings list to mark an ROI review is gone from an AE's quota card (the count stays).",
}, ["rep-my-numbers-outreach"])


def upgrade() -> None:
    for version, title, notes, sims in (_TOOLS, _NUMBERS):
        personas = {sim: sorted(notes) for sim in sims}
        op.get_bind().execute(
            sa.text(
                "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
                "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
            ),
            {"id": uuid.uuid4(), "version": version, "at": datetime(2026, 11, 14), "title": title, "notes": json.dumps(notes), "ids": json.dumps(sims), "personas": json.dumps(personas)},
        )


def downgrade() -> None:
    for version in (_TOOLS[0], _NUMBERS[0]):
        op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": version})
