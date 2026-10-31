"""What Account Research's filters read: columns worked out from each account's research object.

Filled when an account arrives and when it's resubmitted (gtm.modules.sourcing.derive). Rates for turning £, € and ₹ into
US dollars live in settings, so the "best revenue" and "total funding" filters compare like with like.

Revision ID: 187
Revises: 186
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "187"
down_revision = "186"
branch_labels = None
depends_on = None

RATES = '{"GBP": 1.27, "EUR": 1.08, "INR": 0.012}'
TEXT_COLUMNS = ("category", "region", "hq", "core_sor", "fit_type", "money_band", "revenue_best_value", "revenue_best_source", "ownership", "owner_or_investors", "last_round_type", "employees_best")
INDEXED = ("category", "region", "fit_type", "money_band", "ownership", "revenue_best_usd", "funding_total_usd", "last_round_date", "impl_cycle_max_months", "has_negative_signal", "has_ps_hiring", "confidence", "verdict", "tier", "icp_fit", "intent")


def upgrade() -> None:
    for column in TEXT_COLUMNS:
        op.add_column("sourcing_accounts", sa.Column(column, sa.String(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("money_bar_met", sa.Boolean(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("revenue_best_usd", sa.Numeric(18, 2), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("revenue_source_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("sourcing_accounts", sa.Column("funding_total_usd", sa.Numeric(18, 2), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("last_round_date", sa.Date(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("impl_cycle_max_months", sa.Numeric(6, 1), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("negative_signal_types", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"))
    op.add_column("sourcing_accounts", sa.Column("has_negative_signal", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sourcing_accounts", sa.Column("has_ps_hiring", sa.Boolean(), nullable=False, server_default=sa.false()))
    for column in INDEXED:
        op.create_index(f"ix_sourcing_accounts_{column}", "sourcing_accounts", [column])
    op.create_index("ix_sourcing_accounts_negative_signal_types", "sourcing_accounts", ["negative_signal_types"], postgresql_using="gin")
    op.add_column("sourcing_settings", sa.Column("fx_rates", postgresql.JSONB(), nullable=False, server_default=RATES))


def downgrade() -> None:
    op.drop_column("sourcing_settings", "fx_rates")
    op.drop_index("ix_sourcing_accounts_negative_signal_types", table_name="sourcing_accounts")
    for column in INDEXED:
        op.drop_index(f"ix_sourcing_accounts_{column}", table_name="sourcing_accounts")
    for column in ("has_ps_hiring", "has_negative_signal", "negative_signal_types", "impl_cycle_max_months", "last_round_date", "funding_total_usd", "revenue_source_count", "revenue_best_usd", "money_bar_met", *TEXT_COLUMNS):
        op.drop_column("sourcing_accounts", column)
