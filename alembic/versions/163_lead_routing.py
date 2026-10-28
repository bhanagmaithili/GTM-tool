"""Lead routing: who approves inbound leads, who gets each one, and the pickup clock (owner decisions, 2026-10-27).

- ``lead_routing``: one row of workspace settings the sales head edits. Approvers accept or reject
  leads in the inbox. Members are the reps leads can go to, each with whether they're in the
  round robin, which accounts they cover (all, US only, outside the US) and their working hours.
  ``last_pick`` remembers who the rotation gave the last lead to, per territory. The pickup rule
  (the rep's first outreach within 4 working hours, then the approvers an hour later) replaces
  the classic 24-hour reminder only once ``pickup_rule_on`` is set, so nothing changes until then.
- ``inbound_leads.assigned_to_id`` / ``routing_reason``: who an accepted lead went to, and why.
- ``marketing_assignment_reminders.rep_reminded_at``: the new rule's first stage (the rep's own
  reminder) before the approvers' alert, which keeps using ``status``/``sent_at``.

Revision ID: 163
Revises: 162
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "163"
down_revision = "162"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "lead_routing",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("approver_ids", postgresql.ARRAY(UUID), nullable=False, server_default="{}"),
        sa.Column("members", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("default_hours", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("""'{"timezone": "Asia/Kolkata", "start": "09:00", "end": "18:00", "days": ["mon", "tue", "wed", "thu", "fri"]}'::jsonb""")),
        sa.Column("us_countries", postgresql.ARRAY(sa.String()), nullable=False, server_default="{United States}"),
        sa.Column("pickup_hours", sa.Numeric(4, 1), nullable=False, server_default="4"),
        sa.Column("escalate_hours", sa.Numeric(4, 1), nullable=False, server_default="1"),
        sa.Column("pickup_rule_on", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_pick", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_lead_routing_single_row"),
    )  # fmt: skip
    op.add_column("inbound_leads", sa.Column("assigned_to_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("inbound_leads", sa.Column("routing_reason", sa.String(40)))
    op.add_column("marketing_assignment_reminders", sa.Column("rep_reminded_at", sa.DateTime()))


def downgrade() -> None:
    op.drop_column("marketing_assignment_reminders", "rep_reminded_at")
    op.drop_column("inbound_leads", "routing_reason")
    op.drop_column("inbound_leads", "assigned_to_id")
    op.drop_table("lead_routing")
