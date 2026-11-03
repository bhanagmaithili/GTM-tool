"""Partnerships' own prospects, campaigns and Review & send (spec 46.4, 46.7, 46.8; step 4a).

Revision ID: 260
Revises: 258
Create Date: 2026-11-04

Campaign templates, the people in them, their drafts, LinkedIn steps and tasks carry a workspace (46.4). Every row there
is now stays Sales (the column's default), so nothing changes for anyone in Sales. A partial index finds Partnerships'
rows. And one release row.

Revises 258 for now; whoever merges re-points ``down_revision`` at main's single head (259 once the interim LinkedIn fix
is in), so the chain keeps one head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "260"
down_revision = "258"
branch_labels = None
depends_on = None

TABLES = ("sequences", "enrollments", "outreach_draft", "engage_item", "tasks")
VERSION = "v4.26-p-outreach"
_NOTES = {
    "partner": (
        "Partnerships has its own Prospects, Sequences and Review & send. Prospects lists the people at your partner accounts; Mine "
        "means the accounts you're the partner AE or SDR on. When a partner account is assigned to you, a task asks you to start its "
        "campaign. Partner campaigns use partner templates, and their drafts wait for you in Partnerships' Review & send, never in "
        "Sales'. Someone already in a Sales campaign can't join a partner one, and the other way round: you see whose campaign has them."
    ),
    "admin": (
        "Campaigns, drafts, LinkedIn steps and tasks now belong to Sales or Partnerships. A deal opening in either workspace ends a "
        "campaign to that account's people in the other. Partner drafts and replies are written by the partner agents once they're "
        "turned on in Settings > Agents & Workflows; until then partner reps write their own."
    ),
}
_SIMULATIONS = {"partner-review-send": ["partner"]}


def upgrade() -> None:
    for name in TABLES:
        op.add_column(name, sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"))
        op.create_check_constraint(f"ck_{name}_workspace", name, "workspace IN ('sales', 'partner')")
        op.create_index(f"ix_{name}_partner", name, ["workspace"], postgresql_where=sa.text("workspace = 'partner'"))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner outreach in Partnerships', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "sims": json.dumps(list(_SIMULATIONS)), "who": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for name in reversed(TABLES):
        op.drop_index(f"ix_{name}_partner", table_name=name)
        op.drop_constraint(f"ck_{name}_workspace", name, type_="check")
        op.drop_column(name, "workspace")
