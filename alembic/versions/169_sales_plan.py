"""The FY27 sales plan, measured in the CRM (owner decisions, 2026-10-27): attainment only, no pay.

The comp plan pays SDRs on points (a qualified meeting at an M1 account earns 2, at an M2 or M4
account 1) and AEs on first-year ACV against a quota. Finance works out pay; the CRM records what
the plan counts and shows each person their points and attainment.

- ``sales_plan_versions``: the plan's numbers (points per motion, quotas, ramp, activity and
  pipeline targets, the gates), each version effective from a date so a change applies from when
  the Head of Sales says. One version is seeded with the FY27 plan and the BDR Training Manual's
  targets.
- ``sales_plan_people``: who is measured as an SDR or an AE, and when each person's ramp started.
  Seeded with today's active SDRs and AEs, with no ramp date.
- ``meeting_qualifications``: the AE's call on a held first meeting: qualified, not qualified or a
  no-show; the account's motion; the checks the plan asks for (a VP or above attended, the
  economic buyer is known, real pain, a plan to act in 6-8 months, ROI visible from their numbers).
- ``companies.motion``: M1, M2 or M4, set when the AE qualifies a meeting.
- ``deals.first_year_acv``: what counts toward an AE's quota when it differs from the deal value
  (a multi-year contract), and ``deals.founder_role``: whether the CEO sourced the deal (the AE
  keeps the credit) or closed it himself (no quota credit).

Revision ID: 169
Revises: 168
Create Date: 2026-10-27
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "169"
down_revision = "168"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)

# The FY27 plan (Sales Compensation Plan FY27, 10/27/26) and the BDR Training Manual's targets.
FY27 = {
    "fiscal_year_start_month": 1,
    "motions": [
        {"key": "M1", "label": "M1 Enterprise", "points": 2},
        {"key": "M2", "label": "M2 Mid-market & SMB", "points": 1},
        {"key": "M4", "label": "M4 Support", "points": 1},
    ],
    "sdr": {
        "monthly_points": 15,
        "ramp_points": 10,
        "ramp_months": 1,
        "reearn_months": 6,
        "bands": [20, 70, 100],
        "quarter_bands": [100, 200],
        "activity_gate": 80,
        "activity": {"accounts_scored": 200, "touches": 1200, "dials": 800, "qualified_meetings": 10},
    },
    "ae": {
        "annual_quota": 1400000,
        "quarter_quotas": [280000, 350000, 350000, 420000],
        "ramp": {"no_quota_months": 3, "ramp_quarter_quota": 175000},
        "gates": [40, 70, 100, 200],
        "activity_gate": 80,
        "activity": {"qualified_first_meetings": 16, "self_sourced_meetings": 4, "roi_reviews": 3},
        "follow_up_hours": 24,
        "pipeline": {"coverage": 3, "new_qualified_monthly": 400000},
    },
    "qualify_within_days": 3,
    "qualify_cutoff_days": 5,
    "stall_days": 30,
}


def upgrade() -> None:
    op.create_table(
        "sales_plan_versions",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("effective_from", sa.Date(), nullable=False, unique=True),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.get_bind().execute(
        sa.text("INSERT INTO sales_plan_versions (effective_from, settings, note) VALUES (DATE '2026-10-01', CAST(:s AS jsonb), :n)"),
        {"s": json.dumps(FY27), "n": "FY27 plan as written on 2026-10-27"},
    )

    op.create_table(
        "sales_plan_people",
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("plan_role", sa.String(8), nullable=False),
        sa.Column("starts_on", sa.Date()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("plan_role IN ('sdr', 'ae')", name="ck_sales_plan_people_role"),
    )
    op.get_bind().execute(
        sa.text("INSERT INTO sales_plan_people (user_id, plan_role) SELECT id, role FROM users WHERE is_active AND role IN ('sdr', 'ae')")
    )

    op.create_table(
        "meeting_qualifications",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("meeting_id", UUID, sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("motion", sa.String(8)),
        sa.Column("checks", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("note", sa.Text()),
        sa.Column("decided_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("outcome IN ('qualified', 'not_qualified', 'no_show')", name="ck_meeting_qualifications_outcome"),
    )

    op.add_column("companies", sa.Column("motion", sa.String(8)))
    op.add_column("deals", sa.Column("first_year_acv", sa.Numeric(14, 2)))
    op.add_column("deals", sa.Column("founder_role", sa.String(8)))
    op.create_check_constraint("ck_deals_founder_role", "deals", "founder_role IS NULL OR founder_role IN ('sourced', 'closed')")


def downgrade() -> None:
    op.drop_constraint("ck_deals_founder_role", "deals", type_="check")
    op.drop_column("deals", "founder_role")
    op.drop_column("deals", "first_year_acv")
    op.drop_column("companies", "motion")
    op.drop_table("meeting_qualifications")
    op.drop_table("sales_plan_people")
    op.drop_table("sales_plan_versions")
