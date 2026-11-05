"""LinkedIn daily flow with Watchtower 0.3.9: counts of what each page brought in, matched and dropped, per rep (Rakesh, 5 Nov).

Revision ID: 337
Revises: 336
Create Date: 2026-11-05

Counts only, so the first days' scrolls can be followed: the last Sent invitations and Connections reads (received, matched, dropped, when) and the
message monitor's running dropped count. No list and no text is kept. The down_revision is the head this branch was built on; Deploy re-points it.
"""
import sqlalchemy as sa
from alembic import op

revision = "337"
down_revision = "336"
branch_labels = None
depends_on = None

_INTS = ("sweep_matched", "sweep_dropped", "connections_received", "connections_matched", "connections_dropped")


def upgrade() -> None:
    for column in _INTS:
        op.add_column("linkedin_send_rep", sa.Column(column, sa.Integer(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("connections_last_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("monitor_dropped", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("linkedin_send_rep", "monitor_dropped")
    op.drop_column("linkedin_send_rep", "connections_last_at")
    for column in reversed(_INTS):
        op.drop_column("linkedin_send_rep", column)
