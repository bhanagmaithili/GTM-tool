"""AI-written sentences inside a step's own words: {{ai: ...}} (14 Nov).

Revision ID: 485
Revises: 484
Create Date: 2026-11-14

Rakesh, 14 Nov (R11 part 1): a template can hold up to three AI pieces, each written for each person; everything around them goes as the rep
wrote it, and a piece that can't be written holds the draft for the rep. Two job slots (template_pieces and partner.template_pieces, agents,
OFF, holding the ID of the Template Piece Writer CRM agent Studio created on 14 Nov) and a What's new row. No table, no column, no existing row rewritten.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "485"
down_revision = "484"
branch_labels = None
depends_on = None

VERSION = "v5.17-ai-pieces"
SLOTS = ("template_pieces", "partner.template_pieces")
# Template Piece Writer CRM in Studio (created 14 Nov on Rakesh's word in the Studio session). An ID, not a key: both slots stay off until an admin turns them on.
AGENT_ID = "6af7b6c89972241492f08831"
_REP = (
    "A step with your own words can now have a sentence written for each person. In the body of an email or in a LinkedIn note, type {{ai: one sentence "
    "about their recent work}}: everything outside the braces goes exactly as you wrote it, and only that piece is written, from what the CRM knows "
    "about the person and their company. Up to 3 in a step. Write with AI uses them too when you ask for something about each prospect, and tells you "
    "which parts are fixed. In Preview, pick a real prospect and press Write it to see the pieces filled for them. If nothing credible is known for "
    "someone, their message is held for you on Review & send with the gap showing and a note; write the sentence or delete it. Nothing is sent with a "
    "gap: from now on a message with anything left in double braces, an unwritten AI piece or a variable that was blank for them, cannot be approved "
    "until you write or delete it. AI pieces are written once an admin has switched them on; until then every message from such a step is held for you to finish."
)
_ADMIN = _REP + (
    " The switches are the jobs template_pieces (Sales) and partner.template_pieces (Partnerships) in Settings > Agents & Workflows: both ship off, with "
    "their agent already filled in. Each piece step is one small agent call per person, given only their name, title, company, the account's research "
    "summary and recent signals."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-ai-pieces-in-templates": ["ae", "sdr", "partner"], "admin-ai-pieces-in-templates": ["admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    for key in SLOTS:
        bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', :agent, false, '') ON CONFLICT (key) DO NOTHING"), {"key": key, "agent": AGENT_ID})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A sentence written for each person, inside your own template', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key IN ('template_pieces', 'partner.template_pieces')"))
