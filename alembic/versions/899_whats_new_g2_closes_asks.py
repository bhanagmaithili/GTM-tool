"""What's new: a G2 review closes the matching Review ask (18 Nov).

Revision ID: 899
Revises: 898
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "899"
down_revision = "898"
branch_labels = None
depends_on = None

VERSION = "v5.99-g2closes"
_NOTES = {
    "marketing": "When the G2 connection is on, a new G2 review from one of your customers closes that customer's open Review ask by itself: it moves to Done, with a note saying which G2 review it was. It only closes an ask that is still open (asked, or quiet) and only when the reviewer's company matches exactly one customer; an ask someone declined or finished is never touched. Nothing is sent.",
    "marketing_head": "When the G2 connection is on, a new G2 review from one of your customers closes that customer's open Review ask by itself: it moves to Done, with a note saying which G2 review it was. It only closes an ask that is still open and only when the reviewer's company matches exactly one customer; declined or finished asks are never touched. Nothing is sent.",
    "admin": "Once G2 is connected and turned on (Settings > Integrations > G2), its weekly read also closes a customer's open Review ask when a G2 review from that company shows up: the ask moves to Done with a note naming the review. It matches the reviewer's company name exactly to one customer with exactly one open ask, never touches a declined or finished ask, and sends nothing. G2 stays Off until you turn it on.",
}
_SIMULATIONS = {"marketing-g2-closes-asks": ["marketing", "marketing_head"], "admin-g2-closes-asks": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A G2 review closes its Review ask', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
