"""Control panel: the Be there Events channel shows 'See Events tab' as its state (B20-1).

Revision ID: 762
Revises: 761
Create Date: 2026-11-17

Data only. A channel that points at another motion and was seeded as 'On track' gets the state it was meant to show. Idempotent. The number is a placeholder until Build
renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "762"
down_revision = "761"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "UPDATE mp_channel SET state = 'see_events', state_reason = COALESCE(state_reason, 'See the Events tab') "
        "WHERE points_to_motion = 'events' AND state = 'on_track' AND (state_reason IS NULL OR state_reason = 'See the Events tab')"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE mp_channel SET state = 'on_track' WHERE points_to_motion = 'events' AND state = 'see_events'"))
