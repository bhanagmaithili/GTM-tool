"""What's new: SDR activity is touches, dials and qualified meetings; accounts researched is no longer a target (12 Nov).

Revision ID: 411
Revises: 410
Create Date: 2026-11-12

No schema change: a What's new row only. A removal, said plainly. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "411"
down_revision = "410"
branch_labels = None
depends_on = None

VERSION = "v4.87-sdr-acts"
_SDR = "SDR activity is now touches, dials and qualified meetings. Accounts researched and scored is no longer a target: it is gone from your quota and plan cards, and the 80% activity gate is judged on these three only. Nothing else about your points or quota changed."
_AE = "On the team's plan cards, SDR activity is now touches, dials and qualified meetings. Accounts researched and scored is no longer an SDR target. Your own measures did not change."
_ADMIN = "SDR activity is now touches, dials and qualified meetings. Accounts researched and scored is no longer an SDR target: the field is gone from Settings > Sales plan > SDR plan, from the quota tab and from the plan cards, and the 80% activity gate is judged on the three that are left. Plans already saved with the old number still load; it is ignored. Points and quotas are unchanged."
_NOTES = {"sdr": _SDR, "ae": _AE, "partner": _AE, "admin": _ADMIN}
_SIMULATIONS = {"sdr-activity-measures": ["sdr"], "ae-activity-measures": ["ae", "partner"], "admin-activity-measures": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'SDR activity is touches, dials and meetings', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
