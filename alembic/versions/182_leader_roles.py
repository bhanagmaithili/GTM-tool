"""Three roles for the people who lead the team (owner, 2026-10-29), and who holds them:

- ceo: the highest role, with a superadmin's powers. Rakesh.
- sales_head: admin-level, and the CRM shows him the team's numbers instead of a rep's. John.
- marketing_head: marketing's rights plus approving leads, team knowledge and everyone's scorecards. Raghav.

users.role is a plain string, so only the three people change. Each moves only from the role he holds today, so a
deliberate change made since isn't overwritten. Downgrade puts them back.

Revision ID: 182
Revises: 181
Create Date: 2026-10-29
"""
from alembic import op

revision = "182"
down_revision = "181"
branch_labels = None
depends_on = None

PEOPLE = (
    # (email, new role, the roles he may move from, the role he goes back to)
    ("rakesh@beacon.li", "ceo", ("superadmin", "admin"), "superadmin"),
    ("john@beacon.li", "sales_head", ("admin", "ae", "sdr"), "admin"),
    ("raghav@beacon.li", "marketing_head", ("marketing",), "marketing"),
)


def upgrade() -> None:
    for email, role, before, _ in PEOPLE:
        allowed = ", ".join(f"'{r}'" for r in before)
        op.execute(f"UPDATE users SET role = '{role}' WHERE lower(email) = '{email}' AND role IN ({allowed})")


def downgrade() -> None:
    for email, role, _, back in PEOPLE:
        op.execute(f"UPDATE users SET role = '{back}' WHERE lower(email) = '{email}' AND role = '{role}'")
