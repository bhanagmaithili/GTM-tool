"""My templates in the Sales Library: a rep's own wording per kind, Default or Personalized (12 Nov).

Revision ID: 444
Revises: 443
Create Date: 2026-11-12

Rakesh, 12 Nov: deal-cycle emails and replies have two kinds of template, Default and Personalized (the rep's own), kept in the Sales Library.

Schema: a new table rep_template (one row per rep and kind: their wording, and whether the writer follows it). Nothing existing changes;
with no row, every message is written from the default as before.
Data: a What's new row only. Number taken as the next after 443 (the From pick, which ships first); Build renumbers if taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "444"
down_revision = "443"
branch_labels = None
depends_on = None

VERSION = "v5.00-my-wording"
_REP = (
    "Settings, Sales Library has a new tab, My templates. For each kind of deal-cycle email (intro, thanks, follow-ups, reschedule, cancelled, no-show, minutes, "
    "reply to their email) and for a reply in a campaign, you can write your own wording and switch Personalized on. On, drafts of that kind that you send are "
    "written in your wording. Off, they are written from the team's default, as before. To change one email only, edit it on its card. "
    "Campaigns: you can already make your own. In Sequences, press New sequence, or Duplicate a shared one, write each step your way and publish it."
)
_ADMIN = _REP + " The default for each kind is still the prompt in Settings, Prompts. A rep's wording is added to it for the writer, so the team's rules and Beacon facts still apply."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-my-templates": ["ae", "sdr", "partner"], "admin-my-templates": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "rep_template",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("personalized", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "kind", name="uq_rep_template_user_kind"),
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "My templates: your own wording for deal emails and replies", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("rep_template")
