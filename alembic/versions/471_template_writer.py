"""Write the template with AI, in the sequence step editor (14 Nov).

Revision ID: 471
Revises: 470
Create Date: 2026-11-14

Rakesh, 14 Nov (R11, part 3 only): the rep describes the template, the AI writes it, then Convert to template turns the result into a template
with the variables in place, editable afterwards; a small View variables link opens a pop-up. One new table for what the writer was asked,
one new job slot (template_writer, an agent, OFF, holding the ID of the Template Writer CRM agent Studio created on 14 Nov) and a What's new row. No existing row is rewritten.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "471"
down_revision = "470"
branch_labels = None
depends_on = None

VERSION = "v5.15-tmpl-ai"
SLOT = "template_writer"
# Template Writer CRM in Studio (created 14 Nov on Rakesh's word in the Studio session). An ID, not a key: the slot stays off until an admin turns it on.
AGENT_ID = "6af7b7309493cb2f05834a98"
_REP = (
    "In a sequence's step editor, an email or LinkedIn step can now be written for you. Choose Write with AI, describe the template you want in a "
    "sentence or two, and a draft comes back in about a minute with the variables, such as first name and company, already in place. Convert to "
    "template puts it into the step, where you can edit it like any template; Discard leaves your step as it was. It is given no prospect's details: "
    "it writes a template, not a message to one person. Under the text box, View variables lists what each variable fills and what happens when one "
    "is blank. Write with AI appears once an admin has switched the template writer on."
)
_ADMIN = _REP + " The switch is the template_writer job in Settings > Agents & Workflows: it ships off, with its agent already filled in."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-write-template-with-ai": ["ae", "sdr", "partner"], "admin-write-template-with-ai": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "sequence_template_draft",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_id", UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("in_thread", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("step_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(10), nullable=False, server_default="writing"),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("asked_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sequence_template_draft_run", "sequence_template_draft", ["run_id"])
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', :agent, false, '') ON CONFLICT (key) DO NOTHING"), {"key": SLOT, "agent": AGENT_ID})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Have a step's template written for you", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = :key"), {"key": SLOT})
    op.drop_index("ix_sequence_template_draft_run", table_name="sequence_template_draft")
    op.drop_table("sequence_template_draft")
