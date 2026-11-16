"""What's new: the ABM tier and the Tier 1 hunt list (G-04, 16 Nov 2026).

Revision ID: 617
Revises: 616
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "617"
down_revision = "616"
branch_labels = None
depends_on = None

VERSION = "v5.39-abmtier"
_MARKETING = (
    "The Marketing home has a new ABM hunt list card. Add an account to Tier 1 with a reason and it appears in the list, the change is logged, and four setup tasks (name the play, draft the account page, check three persona contacts, check the ad list) land on your Tasks. "
    "Accounts that are already customers, have an open deal or are marked Not a fit or Do not disturb show greyed with the reason, and you can leave any account out yourself. The admins and the marketing head approve each entry; the stamp shows who and when. "
    "Export for LinkedIn downloads the Tier 1 accounts that are not left out as a company list. Nothing is sent."
)
_ADMIN = _MARKETING + " Only marketing roles and admins can change a tier. Partnerships does not show or set it yet."
_REP = "An account that marketing has put on the Tier 1 hunt list now shows a Tier 1 hunt list tag in its header. It is read only for you: marketing sets and changes it, and every change is logged."
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN, "sdr": _REP, "ae": _REP}
_SIMULATIONS = {"marketing-abm-hunt-list": ["marketing", "admin"], "rep-abm-tier-tag": ["sdr", "ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'ABM hunt list', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
