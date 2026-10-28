"""Reports, rebuilt: which version of each scheduled report goes out, and the pod rosters they read.

- ``report_settings``: one row. ``engines`` says, per report (us, india, digest, activity), whether
  the scheduled email is the classic one or the rebuilt one; every report starts on classic, so
  nothing the team receives changes until someone switches it in Settings → Reports.
- ``pods``: the pod rosters, by email, seeded from the hard-coded lists in app/core/pods.py and the
  classic call report so the rebuilt pod reports cover exactly the same reps. ``call_report_skip``
  is who the call report leaves out of its rows while they stay on the pod (Yash is an AE who
  doesn't call).

Revision ID: 167
Revises: 166
Create Date: 2026-10-27
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "167"
down_revision = "166"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)

# As app/core/pods.py and the classic call report had them on 2026-10-28 (Sipra's account is gone).
PODS = [
    {"key": "us", "label": "US Pod", "emails": ["jacob@beacon.li", "pravalika@beacon.li", "mahesh@beacon.li"], "call_report_skip": []},
    {"key": "india", "label": "India Pod", "emails": ["dyuthith@beacon.li", "yash@beacon.li", "bhavya@beacon.li", "sandeep@beacon.li"],
     "call_report_skip": ["yash@beacon.li"]},
]  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "report_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("engines", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("pods", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_report_settings_single_row"),
    )
    op.get_bind().execute(sa.text("INSERT INTO report_settings (id, engines, pods) VALUES (1, '{}'::jsonb, CAST(:pods AS jsonb))"), {"pods": json.dumps(PODS)})


def downgrade() -> None:
    op.drop_table("report_settings")
