"""What's new: qualified pipeline by close date, and every My numbers figure opens the list it counts (12 Nov).

Revision ID: 443
Revises: 442
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "443"
down_revision = "442"
branch_labels = None
depends_on = None

VERSION = "v4.91-drills"
_SDR = "On My numbers, each figure now opens the list it counts: the steps under Your accounts (Given to an SDR, Prospected, Reached, Responded, Meeting booked and the deal steps) open Accounts or Deals filtered to exactly those, People reached and Responded open Prospects, Meetings booked opens Deals, and Calls and Emails open the calls and emails counted. A bar on the page says which figure it came from, with Clear. People reached and Responded now count only people at live accounts, the same people the list can show. Zeros stay plain text."
_AE = "Qualified pipeline is now counted by close date. The Quota tab shows what closes this quarter (against what is still to close) and next quarter side by side, then Closing later, No close date and Close date has passed, which count in neither quarter. Next-quarter cover is the pipeline closing next quarter against 3 times its quota, and the Coverage and Qualified pipeline cards on My numbers use the quarter's close-date pipeline, so they can read lower than before when deals are undated or dated later. Every card on My numbers also opens the list it counts (deals, accounts, people, calls, emails) with a bar saying which figure it came from. Put a close date on a qualified deal to bring it into a quarter."
_ADMIN = _AE + " The same links work from the team table for each person's pipeline."
_NOTES = {"sdr": _SDR, "ae": _AE, "admin": _ADMIN}
_SIMULATIONS = {"ae-pipeline-close-date": ["ae", "admin"], "sdr-my-numbers-links": ["sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pipeline by close date, and My numbers opens its lists', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
