"""WhatsApp, iMessage and video pitch steps, on Review & send (14 Nov).

Revision ID: 489
Revises: 488
Create Date: 2026-11-14

Rakesh, 14 Nov (R15, revised plan): these are steps of the sequence on their own timing, sent by the rep by hand; Review & send shows one card
per due touch with the message, Copy, Open WhatsApp and Mark sent. The draft table's allowed channels gain whatsapp, imessage and video_pitch,
and a What's new row. No existing row is rewritten: WhatsApp tasks already open on My day stay there until done.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "489"
down_revision = "488"
branch_labels = None
depends_on = None

VERSION = "v5.18-hand-touch"
_BEFORE = "channel IN ('email', 'linkedin_connect', 'linkedin_message', 'call_task', 'reply_email', 'reply_linkedin')"
_AFTER = "channel IN ('email', 'linkedin_connect', 'linkedin_message', 'call_task', 'reply_email', 'reply_linkedin', 'whatsapp', 'imessage', 'video_pitch')"
_REP = (
    "A sequence can now have iMessage and Video pitch steps as well as WhatsApp. They are steps like any other, with their own wait, and you send them "
    "yourself. In a campaign you review, each one now shows on Review & send when it is due, as a card with the message from the step (name and company "
    "filled in), Copy, and Mark sent. A WhatsApp card also has Open WhatsApp, which opens WhatsApp Web with their number and the message ready. Nothing "
    "is sent by the CRM and nothing is checked: Mark sent is your word, it is logged on their timeline, and the campaign moves to its next step. "
    "Moved, not removed: the Log WhatsApp task for these campaigns no longer appears on My Day; it is the card on Review & send. WhatsApp tasks already "
    "open on My Day stay there until you finish them, and sequences that send without review still use My Day. A WhatsApp or iMessage step is skipped "
    "for someone with no phone number."
)
_ADMIN = _REP + (
    " These touches are by hand and unverified. Each is counted once, on the day it is marked sent, as an activity of its own type (whatsapp, imessage, "
    "video_pitch), never as a call, an email or a LinkedIn touch."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-hand-touch-steps": ["ae", "sdr", "partner"], "admin-hand-touch-steps": ["admin"]}


def upgrade() -> None:
    op.drop_constraint("ck_outreach_draft_channel", "outreach_draft", type_="check")
    op.create_check_constraint("ck_outreach_draft_channel", "outreach_draft", _AFTER)
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'WhatsApp, iMessage and video pitch steps, on Review & send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM outreach_draft WHERE channel IN ('whatsapp', 'imessage', 'video_pitch')"))
    op.drop_constraint("ck_outreach_draft_channel", "outreach_draft", type_="check")
    op.create_check_constraint("ck_outreach_draft_channel", "outreach_draft", _BEFORE)
