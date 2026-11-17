"""What's new: Directories in the Marketing menu (W2, fix-list #10).

Revision ID: 779
Revises: 778
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "779"
down_revision = "778"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktdirs"
_NOTES = {
    "marketing": "New in the Marketing menu: Directories. One list of the directories and marketplaces where Beacon is listed: who owns each, our listing link, how far it has got (Not listed, Drafting, In review, Posted) and a tracked link to paste into the listing. Make the listing text from a row and it goes through the approval steps in Review & send; the row shows where it is. When it is live, Mark as posted with the address, and its Measure task follows. The page shows the leads and website sessions each listing brings. Nothing is posted from the CRM.",
    "admin": "Directories adds a weekly live check for listings (Marketing control panel, Audits: Directory listing live check). It is off; it needs the Studio agent id and the audit switch before it runs. A failed check never un-posts a listing; it records the date. Who approves listing text is set in Approval settings, as for other kinds of piece.",
}
_SIMULATIONS = {"marketing-directories": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Directories', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
