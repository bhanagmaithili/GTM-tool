"""Partner accounts (spec 46.4, 46.4a): a company's own row in Partnerships, and a sales deal's partner.

Revision ID: 255
Revises: 256
Create Date: 2026-11-03

- ``company_workspace``: one row per company per workspace other than Sales, with its partner AE and SDR, status and
  tags. Sales keeps its values on ``companies``; nothing in Sales moves.
- ``deals.source_partner_company_id`` and ``deals.partner_role`` (sourced, influenced, co_sell): a sales deal a partner
  brought in or helped with.
The tag lists' defaults live in the code (gtm/modules/accounts/partner_vocabulary.py), so no picklist rows are written.
Every company with a live partner deal gets its partner row, owned as that deal is (Rakesh, 3 Nov). The downgrade drops
the table, so it takes only those rows with it.

It follows 256 (spec 52), the last migration on main when it merged; 252 to 254 belong to builds not merged yet, and
whichever merges later re-points its own ``down_revision`` so the chain keeps one head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "255"
down_revision = "256"
branch_labels = None
depends_on = None

VERSION = "v4.24-p-accounts"
_NOTES = {
    "partner": (
        "Partnerships has its own Accounts. Each partner has a partner AE and SDR from the partnerships team, and its live partner deals "
        "take the same pair. Tag partners by type, platforms, tier, motion and source, and filter the list by any of them. A partner's record "
        "says when Sales works the company too, and lists the sales deals it sourced, influenced or co-sold: name the partner on one from there."
    ),
    "admin": (
        "Partnerships has its own Accounts, with partner owners and tags. Anyone in Partnerships can add to the tag lists in Settings > Fields "
        "& options > Partnerships. A company only Partnerships works stays out of Sales lists, counts and search. Sales deals a partner brought "
        "show \"Partner: <name>\"."
    ),
}


def upgrade() -> None:
    op.create_table(
        "company_workspace",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False),
        sa.Column("ae_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("sdr_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(32)),
        sa.Column("status_reason", sa.Text()),
        sa.Column("tier", sa.String(32)),
        sa.Column("motion", sa.String(32)),
        sa.Column("partner_types", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("source", sa.String(64)),
        sa.Column("platforms", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("practice", JSONB),
        sa.Column("intent_level", sa.String(16)),
        sa.Column("intent_updated_at", sa.DateTime()),
        sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("workspace <> 'sales'", name="ck_company_workspace_not_sales"),
        sa.UniqueConstraint("company_id", "workspace", name="uq_company_workspace"),
    )
    op.create_index("ix_company_workspace_workspace_ae", "company_workspace", ["workspace", "ae_id"])
    op.add_column("deals", sa.Column("source_partner_company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")))
    op.add_column("deals", sa.Column("partner_role", sa.String(16)))
    op.create_check_constraint("ck_deals_partner_role", "deals", "partner_role IS NULL OR partner_role IN ('sourced', 'influenced', 'co_sell')")
    op.create_index("ix_deals_source_partner_company", "deals", ["source_partner_company_id"], postgresql_where=sa.text("source_partner_company_id IS NOT NULL"))
    # Every company with a live partner deal is a partner account, owned as that deal is (its earliest one, if several).
    # On 3 Nov that's the six companies moved by the 46.11 tool. Their sales AE and SDR stay, so they stay in Sales too.
    op.execute(
        "INSERT INTO company_workspace (id, company_id, workspace, ae_id, sdr_id, created_at, updated_at) "
        "SELECT gen_random_uuid(), first.company_id, 'partner', first.assigned_to_id, first.sdr_id, now(), now() FROM ("
        "  SELECT DISTINCT ON (company_id) company_id, assigned_to_id, sdr_id FROM deals"
        "  WHERE workspace = 'partner' AND deleted_at IS NULL AND company_id IS NOT NULL ORDER BY company_id, created_at"
        ") AS first ON CONFLICT DO NOTHING"
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner accounts', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "sims": json.dumps(["partner-accounts"]), "who": json.dumps({"partner-accounts": ["partner"]})},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_deals_source_partner_company", table_name="deals")
    op.drop_constraint("ck_deals_partner_role", "deals", type_="check")
    op.drop_column("deals", "partner_role")
    op.drop_column("deals", "source_partner_company_id")
    op.drop_index("ix_company_workspace_workspace_ae", table_name="company_workspace")
    op.drop_table("company_workspace")
