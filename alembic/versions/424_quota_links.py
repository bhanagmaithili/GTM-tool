"""What's new: every figure on the Quota tab opens the list it counts (12 Nov).

Revision ID: 424
Revises: 421
Create Date: 2026-11-12

No schema change: a What's new row only. Number from CRM Agent; the parent is the base's head and Build sets it to the train's head when it merges.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "424"
down_revision = "421"
branch_labels = None
depends_on = None

VERSION = "v4.86-qlinks"
_SDR = "Every figure on your Quota tab is now a link: points and the meetings behind them, meetings waiting on the AE's call, touches and dials (the calls, emails and LinkedIn touches counted), and qualified meetings. It opens the Meetings page or the list of activity filtered to you and the same month or quarter, with exactly the count you clicked. A zero stays plain text."
_AE = "Every figure on your Quota tab is now a link: first-year ACV won opens the deals that count, 'won with no amount' the ones to fix, qualified pipeline and new qualified pipeline their deals, and qualified first meetings, self-sourced, marked, follow-ups, ROI reviews and the meetings waiting on your call open the Meetings page filtered to you and the same period. A zero stays plain text."
_ADMIN = _AE + " On the team table each person's points, closures and next-quarter cover open the same lists for them, and in Needs attention the meetings waiting on an AE, those with no SDR, and the people with no start date are links too. Pages opened this way show a bar saying which figure they came from, with Clear to leave it; the link is shareable, and nobody sees through it what they could not see already."
_NOTES = {"sdr": _SDR, "ae": _AE, "admin": _ADMIN}
_SIMULATIONS = {"sdr-quota-links": ["sdr"], "ae-quota-links": ["ae"], "admin-quota-links": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Every Quota figure opens the list it counts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
