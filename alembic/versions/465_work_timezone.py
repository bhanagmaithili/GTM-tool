"""A rep's work time zone: when their nightly batch is written and where their daily room turns over (14 Nov).

Revision ID: 465
Revises: 464
Create Date: 2026-11-14

Rakesh, 14 Nov: reps pick PST, CST, EST or IST and the daily batch refreshes at midnight of that zone; the browser's "today" stays on browser time.
Schema: users.work_timezone, a nullable IANA name. Unset means the workspace's zone, as before. Nothing else changes.
Number 465 is a placeholder after head 464 (train-229): Build renumbers and re-parents it in landing order.
"""
import sqlalchemy as sa
from alembic import op

revision = "465"
down_revision = "464"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("work_timezone", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "work_timezone")
