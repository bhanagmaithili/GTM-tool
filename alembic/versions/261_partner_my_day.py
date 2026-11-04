"""Partnerships' own My day, Meetings and bell (spec 46.7, 46.8; step 4b).

Revision ID: 261
Revises: 267
Create Date: 2026-11-04

Meetings and notifications carry a workspace (46.4). Every row there is now stays Sales (the column's default), so nothing
changes for anyone in Sales; the calendar, tl;dv and the mailbox attach what's next by who's on it (46.7). A partial index
finds Partnerships' rows. And one release row.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "261"
down_revision = "267"
branch_labels = None
depends_on = None

TABLES = ("meetings", "notifications")
VERSION = "v4.27-p-my-day"
_NOTES = {
    "partner": (
        "Partnerships has its own My day, Meetings and Tasks. My day shows what's due on your partner accounts: follow-ups, partner "
        "campaign steps, replies, meetings and your partner deals, and nothing from Sales. A meeting or email with a company Sales also "
        "works lands on the side with an open deal the person is on, else on the side whose owner is on it."
    ),
    "admin": (
        "Meetings and the bell now belong to Sales or Partnerships. Day review has a Partnerships tab. Partner deal assistance, partner "
        "intent and partner chat alerts start once their partner jobs and chat webhook are set in Settings."
    ),
}
_SIMULATIONS = {"partner-my-day": ["partner"]}


def upgrade() -> None:
    for name in TABLES:
        op.add_column(name, sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"))
        op.create_check_constraint(f"ck_{name}_workspace", name, "workspace IN ('sales', 'partner')")
        op.create_index(f"ix_{name}_partner", name, ["workspace"], postgresql_where=sa.text("workspace = 'partner'"))
    # Partnerships' chat space for its alerts (46.10), with no webhook: until Rakesh pastes one in Settings > Notifications,
    # a partner alert goes to the person only, never to Sales' spaces.
    op.execute("INSERT INTO notification_chat_spaces (id, key, name, enabled) SELECT gen_random_uuid(), 'partner_leads', 'Partner Leads', true "
               "WHERE NOT EXISTS (SELECT 1 FROM notification_chat_spaces WHERE key = 'partner_leads')")
    # A meeting already on a partner deal is Partnerships'.
    op.execute("UPDATE meetings m SET workspace = 'partner' FROM deals d WHERE d.id = m.deal_id AND d.workspace = 'partner'")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'My day in Partnerships', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "sims": json.dumps(list(_SIMULATIONS)), "who": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.execute("DELETE FROM notification_chat_spaces WHERE key = 'partner_leads' AND webhook_sealed IS NULL")
    for name in reversed(TABLES):
        op.drop_index(f"ix_{name}_partner", table_name=name)
        op.drop_constraint(f"ck_{name}_workspace", name, type_="check")
        op.drop_column(name, "workspace")
