"""What's new: an account moves between Sales and Partnerships only when you confirm (A9b, Rakesh 15 Nov).

Revision ID: 525
Revises: 524
Create Date: 2026-11-15

No schema change: a What's new row only (532 is unused). Deploy renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "525"
down_revision = "524"
branch_labels = None
depends_on = None

VERSION = "v5.22-p-move"
_MOVE = "An account can now move between Sales and Partnerships, but only when you confirm it. Pick an AE from the other side on a backlog account and a box asks, for example, 'Northwind will move to Sales (it leaves Partnerships). Continue?'. It lists the people that move, the open campaigns and drafts that will stop, and the open deals, which stay where they are. You choose the motion on the new side (M1 for Sales, M3 for Partnerships by default). Nothing moves until you confirm."
_AFTER = " After a move the account lives on one side only and every number counts it there: Sales counts it while it is Sales, Partnerships while it is Partnerships. The old side's campaigns and drafts are stopped with the reason, not deleted, and a deal never changes workspace by itself. The account's history shows who moved it and when."
_PARTNER = _MOVE + _AFTER + " When something leaves Partnerships, Shahrukh and Anandraj get a bell alert."
_SALES = _MOVE + _AFTER
_NOTES = {"partner": _PARTNER, "admin": _PARTNER, "ae": _SALES, "sdr": _SALES}
_SIMULATIONS = {"account-moves-between-sides": ["ae", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Moving an account between Sales and Partnerships', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
