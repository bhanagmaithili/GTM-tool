"""Marketing leads: Sales or Partnership (R24 part B, 15 Nov 2026).

Revision ID: 523
Revises: 522
Create Date: 2026-11-15

A lead gets a side (sales, partnership or unclear) and a motion from the qualifier or a person; two switches on lead automation (partnership
routing, 24-hour alert), both OFF; a "Partnership leads" chat space seeded off with no webhook, like Marketing leads. Nothing is sent and no lead changes.
"""
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "523"
down_revision = "522"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_leads", sa.Column("side", sa.String(16), nullable=True))
    op.add_column("inbound_leads", sa.Column("motion", sa.String(8), nullable=True))
    op.add_column("inbound_leads", sa.Column("also_partner", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("inbound_leads", sa.Column("partner_fit", sa.String(16), nullable=True))
    op.add_column("inbound_leads", sa.Column("side_set_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.create_check_constraint("ck_inbound_leads_side", "inbound_leads", "side IS NULL OR side IN ('sales', 'partnership', 'unclear')")
    op.create_index("ix_inbound_leads_side", "inbound_leads", ["side"])
    op.add_column("lead_automation", sa.Column("partner_route_on", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("lead_automation", sa.Column("partner_alert_on", sa.Boolean(), nullable=False, server_default=sa.false()))
    # Who the 24-hour alert tags (emails); empty means the partner SDR in Sourcing settings and the partner reviewers.
    op.add_column("notification_chat_spaces", sa.Column("late_alert_emails", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.get_bind().execute(sa.text(
        "INSERT INTO notification_chat_spaces (id, key, name, webhook_sealed, enabled) "
        "SELECT :id, 'partnership_leads', 'Partnership leads', NULL, false WHERE NOT EXISTS (SELECT 1 FROM notification_chat_spaces WHERE key = 'partnership_leads')"
    ), {"id": uuid.uuid4()})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM notification_chat_spaces WHERE key = 'partnership_leads' AND webhook_sealed IS NULL"))
    op.drop_column("notification_chat_spaces", "late_alert_emails")
    op.drop_column("lead_automation", "partner_alert_on")
    op.drop_column("lead_automation", "partner_route_on")
    op.drop_index("ix_inbound_leads_side", table_name="inbound_leads")
    op.drop_constraint("ck_inbound_leads_side", "inbound_leads", type_="check")
    for name in ("side_set_by_id", "partner_fit", "also_partner", "motion", "side"):
        op.drop_column("inbound_leads", name)
