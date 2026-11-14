"""What's new: Sales review table, the right calls, your own action items (14 Nov).

Revision ID: 515
Revises: 514
Create Date: 2026-11-14

No schema change: a What's new row only (the schema change is 508). Number and parent from Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "515"
down_revision = "514"
branch_labels = None
depends_on = None

VERSION = "v5.21-review2"
_ADMIN = (
    "On Sales review: (1) The rest of the pipeline is now one table: a row per AE with open deals, value, a column for each stage, the deals past their limit and a totals row. "
    "Press + on a row, or any number, to see that AE's deals: account, stage, value, days in stage and next step. (2) A list of meetings booked now says why each is credited: "
    "the SDR set on the deal, or the account's SDR when the deal has none. (3) Show review meeting summary lists only calls you were in: your review first, other calls you were in "
    "next, and notes whose guests aren't known under Not sure whose. Use meetings like this every week puts next week's matching call on top. (4) Add action item: type it, pick who "
    "and a due date; with a person it is approved at once (a task on their My Day and a bell), with nobody it is saved as no owner yet. (5) Past reviews lists earlier reviews so you can reopen one and add to it."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-review-tools": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sales review: pipeline table, the right calls, your own action items', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
