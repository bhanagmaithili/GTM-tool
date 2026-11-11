"""Quotas as a table, April fiscal year, start dates for the people who were here before the plan, and What's new for the Quota tab (12 Nov).

Revision ID: 406
Revises: 405
Create Date: 2026-11-12

Number and parent from Deploy's file.

- ``plan_quotas``: one quota per kind (an AE's closure quota for a quarter, an SDR's points for a month), period and, optionally, person.
  Seeded with the owner's AE quotas: $250K Oct to Dec 2026, $280K Jan to Mar 2027, then the comp plan's 280/350/350/420 from April 2027.
- The plan's fiscal year starts in April (quarters stay the same three-month blocks; only the year's name and the yearly figures move).
- A generic rule, not a hand edit: anyone on the plan with no start date whose account was made before the plan began (1 Oct 2026)
  is treated as started a year ago, so they are past ramp. Anyone newer keeps an empty date, which the page shows as "start date needed", except Will Schreiner, whose start date the owner gave as 23 Oct 2026.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "406"
down_revision = "405"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
QUOTAS = [("2026-10-01", 250000, "Owner, 12 Nov 2026"), ("2027-01-01", 280000, "Owner, 12 Nov 2026"), ("2027-04-01", 280000, "FY27 comp plan Q1"),
          ("2027-07-01", 350000, "FY27 comp plan Q2"), ("2027-10-01", 350000, "FY27 comp plan Q3"), ("2028-01-01", 420000, "FY27 comp plan Q4")]
VERSION = "v4.84-quota"
_SDR = "Sales analytics now opens on a Quota tab: your points against the month's quota, your activity against the plan's targets and the 80% gate, and the meetings waiting on an AE's call. Switch between month and quarter at the top. Your start date now sets your ramp month: if it says Start date needed, ask the Head of Sales."
_AE = "Sales analytics now opens on a Quota tab: first-year ACV won this quarter against your quota, the pipeline you need for next quarter (3x its quota), this month's or quarter's activity targets, and the first meetings waiting on your call. When you mark a first meeting qualified, the account's motion is pre-selected from the ICP check and you confirm it; mark a held client meeting as an ROI review to count it."
_ADMIN = "Sales analytics opens on a Quota tab: the whole team's points, closures against quota, pipeline cover and activity in one table, and each person's page as they see it. Quotas are now a table in Settings > Sales plan: set an AE's quarter or an SDR's month for everyone in the role or for one person (a person's own row wins and covers their ramp). The fiscal year now starts in April, and people who joined before the plan began were given a start date a year back, Will's is 23 Oct 2026, and anyone else new shows Start date needed until you set it."
_NOTES = {"sdr": _SDR, "ae": _AE, "admin": _ADMIN}
_SIMULATIONS = {"sdr-quota-tab": ["sdr"], "ae-quota-tab": ["ae"], "admin-quota-tab": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "plan_quotas",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('ae_closure', 'sdr_points')", name="ck_plan_quotas_kind"),
    )
    op.create_index("uq_plan_quotas_role", "plan_quotas", ["kind", "period_start"], unique=True, postgresql_where=sa.text("user_id IS NULL"))
    op.create_index("uq_plan_quotas_person", "plan_quotas", ["kind", "period_start", "user_id"], unique=True, postgresql_where=sa.text("user_id IS NOT NULL"))
    bind = op.get_bind()
    for start, amount, note in QUOTAS:
        bind.execute(sa.text("INSERT INTO plan_quotas (kind, period_start, amount, note) VALUES ('ae_closure', CAST(:s AS date), :a, :n)"), {"s": start, "a": amount, "n": note})
    bind.execute(sa.text("UPDATE sales_plan_versions SET settings = jsonb_set(settings, '{fiscal_year_start_month}', '4') WHERE settings->>'fiscal_year_start_month' = '1'"))
    bind.execute(sa.text(
        "UPDATE sales_plan_people p SET starts_on = (CURRENT_DATE - INTERVAL '1 year')::date FROM users u "
        "WHERE u.id = p.user_id AND p.starts_on IS NULL AND u.created_at < TIMESTAMP '2026-10-01'"))
    # The owner gave one newer person's start date (12 Nov 2026): Will Schreiner started on 23 Oct 2026, so he is in his ramp month. Anyone else who is new keeps an empty date.
    bind.execute(sa.text("UPDATE sales_plan_people p SET starts_on = DATE '2026-10-23' FROM users u WHERE u.id = p.user_id AND p.starts_on IS NULL AND u.name = 'Will Schreiner'"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sales analytics opens on your quota', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("uq_plan_quotas_person", table_name="plan_quotas")
    op.drop_index("uq_plan_quotas_role", table_name="plan_quotas")
    op.drop_table("plan_quotas")
    # The April fiscal year and the start dates stay: undoing them would guess at what an admin changed since.
