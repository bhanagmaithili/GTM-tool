"""What's new: Partnerships alerts, Engage items, Start campaign cards and per-workspace Review & send (13 Nov).

Revision ID: 445
Revises: 444
Create Date: 2026-11-13

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "445"
down_revision = "444"
branch_labels = None
depends_on = None

VERSION = "v4.96-partner-gaps"
_REP = 'Partnerships now has its own alerts and starting points, the same as Sales. When a prospect replies to a Partnerships campaign, the alert shows in the Partnerships bell and Inbox for the partnerships team (before, it showed in Sales). A Not found on LinkedIn alert from a Partnerships step also shows in the Partnerships bell. A post, comment or job change on an account only Partnerships works now gives its partner AE an item in Engage on LinkedIn on the Partnerships My day. A partner account that did not come through Assign AE, for example a partner import, now gets its own Start campaign card on Review & send once it has people ready, so you can start the campaign. If you work in both Sales and Partnerships, Review & send now shows only the reply decisions, paused campaigns and holds of the workspace you are in. Partnerships also now lets one person be both the AE and the SDR on a partner account; that pick used to be refused. Nothing is sent or changed for you.'
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-partner-gaps": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships gets its own alerts, Engage items and Start campaign cards', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
