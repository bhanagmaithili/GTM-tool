"""What's new: the Pricing calculator opens for everyone in Partnerships (15 Nov 2026). A What's new row only.

Revision ID: 535
Revises: 534
Create Date: 2026-11-14
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "535"
down_revision = "534"
branch_labels = None
depends_on = None

VERSION = "v5.30-partprice"
_PARTNER = (
    "Pricing is now open for everyone in Partnerships, under Tools > Pricing. Type the team size and read the pricing analysis, either for a client you are talking to or just in general. "
    "It is the same calculator Sales uses. Nothing you type is saved or sent, and Safe mode hides the exact internal numbers. "
    "The pricing rules behind the numbers are changed by admins only. Pricing is still not for the client's eyes: if an email or draft quotes a price it still waits for John or Rakesh to approve it."
)
_ADMIN = (
    "Pricing is now open for everyone in Partnerships, under Tools > Pricing, as the same calculator Sales uses, for client pricing analyses or in general. "
    "The pricing rules stay admin-edited, as on Sales: they are changed in code, and there is no new screen for them. Sales is unchanged."
)
_NOTES = {"partner": _PARTNER, "admin": _ADMIN}
_SIMULATIONS = {"partner-pricing": ["partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pricing for everyone in Partnerships', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
