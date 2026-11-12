"""What's new: the Quota tab counts the Sales workspace only (12 Nov).

Revision ID: 427
Revises: 426
Create Date: 2026-11-12

No schema change: a What's new row only. First meetings and deals in the Partnerships workspace no longer count towards the sales
quota figures (Rakesh, 12 Nov: "No, sales only"). Number and parent from Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "427"
down_revision = "426"
branch_labels = None
depends_on = None

VERSION = "v4.88-qsales"
_SDR = "Your Quota counts first meetings in the Sales workspace only. A first meeting that belongs to the Partnerships workspace no longer adds points or shows as waiting on an AE's call, so your points or pending points can be lower than before. The list each figure opens always matches it."
_AE = "Your Quota now counts first meetings in the Sales workspace only: a first meeting in the Partnerships workspace no longer counts towards qualified, self-sourced, marked or held meetings, or the meetings waiting on your call, so those can be lower than before. First-year ACV, pipeline and next-quarter cover were already Sales-only and are unchanged. The list each figure opens always matches it."
_ADMIN = "The Quota tab now counts first meetings in the Sales workspace only: first meetings in the Partnerships workspace no longer count in points, the meetings waiting on an AE's call, those with no SDR, or the qualified and held meeting figures, so some of these went down. Deals were and stay Sales-only, so first-year ACV, pipeline and cover did not change. The page a figure opens now matches the figure for you."
_NOTES = {"sdr": _SDR, "ae": _AE, "admin": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Quota counts the Sales workspace only', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps([]), "personas": json.dumps({})},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
