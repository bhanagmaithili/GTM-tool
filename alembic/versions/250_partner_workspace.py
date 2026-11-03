"""The Partnerships workspace's foundation (spec 46): deals carry a workspace, the partner pipeline has its own stages, and four people may work there.

Revision ID: 250
Revises: 235
Create Date: 2026-11-03

Every deal there is now stays Sales (the column's default), so nothing changes for anyone in Sales. The partner stages (46.5) get
their own columns beside the sales ones; empty means the defaults in gtm/modules/deals/partner_stages.py. Admins hold
``partner_workspace`` by role; it's also given to the four people 46.1 names, by email, unless someone already decided otherwise
for them, which makes Partnerships where Shahrukh and Anandraj open. And one release row.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "250"
down_revision = "235"
branch_labels = None
depends_on = None

VERSION = "v4.14-partners"
# Shahrukh, Anandraj, Rakesh and John (46.1).
_PARTNER_TEAM = ("shahruk@beacon.li", "anand@beacon.li", "rakesh@beacon.li", "john@beacon.li")
# Stage notes as in sales (46.5), added to a saved stage rules list; a list never saved reads them from the code's defaults.
_PARTNER_RULES = [
    {"value": "p_signed", "label": "Signed", "color": "gray", "hint": None, "items": None, "flags": {"shows_close_date": True, "needs_note": True}},
    {"value": "p_not_a_fit", "label": "Not a fit", "color": "gray", "hint": None, "items": None,
     "flags": {"requires_close_reason": True, "lost_after_qualified": True, "needs_note": True}},
    {"value": "p_on_hold", "label": "On hold", "color": "gray", "hint": None, "items": None, "flags": {"asks_close_reason": True, "needs_note": True}},
    {"value": "p_lost", "label": "Lost", "color": "gray", "hint": None, "items": None, "flags": {"requires_close_reason": True, "counts_as_lost": True, "needs_note": True}},
    {"value": "p_dormant", "label": "Dormant", "color": "gray", "hint": None, "items": None, "flags": {"lost_after_qualified": True, "needs_note": True}},
]
_NOTES = {
    "partner": (
        "Partnerships has its own workspace. The switcher at the top of the sidebar moves you between Sales and Partnerships, and the CRM "
        "remembers which one you were in. Partnerships has its own pipeline, from Identified to Active, with Not a fit, On hold, Lost and "
        "Dormant as closed lanes, and Partner sourcing sits in its menu. Your sales deals stay in Sales. Partner accounts, prospects, "
        "My day and analytics follow in the next releases."
    ),
    "admin": (
        "Admins can open Partnerships with the switcher at the top of the sidebar: Partner sourcing and the partner pipeline are there now. "
        "Roles & permissions has a new permission, Work in Partnerships, which admins have and others can be given. Settings > Pipeline "
        "has a Sales | Partnerships choice. You still open in Sales."
    ),
}


def upgrade() -> None:
    op.add_column("deals", sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"))
    op.create_index("ix_deals_workspace", "deals", ["workspace"])
    op.add_column("workspace_settings", sa.Column("partner_stage_settings", sa.JSON(), nullable=True))
    op.add_column("workspace_settings", sa.Column("partner_funnel_config", JSONB(), nullable=True))
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE picklists SET options = options || COALESCE((SELECT jsonb_agg(rule) FROM jsonb_array_elements(CAST(:rules AS jsonb)) rule "
            "WHERE NOT EXISTS (SELECT 1 FROM jsonb_array_elements(picklists.options) saved WHERE saved->>'value' = rule->>'value')), '[]'::jsonb) "
            "WHERE entity = 'deal' AND field = 'stage_rules'"
        ),
        {"rules": json.dumps(_PARTNER_RULES)},
    )
    bind.execute(
        sa.text(
            "INSERT INTO user_permissions (user_id, capability, allowed, updated_at) "
            "SELECT id, 'partner_workspace', true, now() FROM users WHERE lower(email) = ANY(:emails) ON CONFLICT DO NOTHING"
        ),
        {"emails": list(_PARTNER_TEAM)},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships, its own workspace', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) "
            "ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES),
            "sims": json.dumps(["partner-workspace"]), "who": json.dumps({"partner-workspace": ["partner"]}),
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM user_permissions WHERE capability = 'partner_workspace'"))
    bind.execute(
        sa.text(
            "UPDATE picklists SET options = (SELECT COALESCE(jsonb_agg(saved), '[]'::jsonb) FROM jsonb_array_elements(picklists.options) saved "
            "WHERE NOT (saved->>'value' LIKE 'p\\_%')) WHERE entity = 'deal' AND field = 'stage_rules'"
        )
    )
    op.drop_column("workspace_settings", "partner_funnel_config")
    op.drop_column("workspace_settings", "partner_stage_settings")
    op.drop_index("ix_deals_workspace", table_name="deals")
    op.drop_column("deals", "workspace")
