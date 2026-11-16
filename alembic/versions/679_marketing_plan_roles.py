"""Control panel: owner and approver as roles on channels (Ask 2).

Revision ID: 679
Revises: 678
Create Date: 2026-11-16

Adds two nullable columns to mp_channel and fills them from the owner and approver notes that match a role exactly (the seed kept "Account owner", "Demo team"
and so on as notes). Nothing else changes; a person already chosen still wins. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "679"
down_revision = "678"
branch_labels = None
depends_on = None

ROLES = {"account owner": "account_owner", "product": "product", "client step": "client_step", "named answerer": "named_answerer", "demo team": "demo_team",
         "to assign": "to_assign", "host to name": "host_to_name", "agent": "marketing_agent", "marketing agent": "marketing_agent"}


def upgrade() -> None:
    op.add_column("mp_channel", sa.Column("owner_role", sa.String(24), nullable=True))
    op.add_column("mp_channel", sa.Column("approver_role", sa.String(24), nullable=True))
    bind = op.get_bind()
    for note, role in ROLES.items():
        bind.execute(sa.text("UPDATE mp_channel SET owner_role = :r WHERE lower(trim(owner_note)) = :n AND owner_user_id IS NULL"), {"r": role, "n": note})
        bind.execute(sa.text("UPDATE mp_channel SET approver_role = :r WHERE lower(trim(approver_note)) = :n AND approver_user_id IS NULL"), {"r": role, "n": note})


def downgrade() -> None:
    op.drop_column("mp_channel", "approver_role")
    op.drop_column("mp_channel", "owner_role")
