"""What's new for the emails, LinkedIn, Prospects, Accounts and My Day changes of 2 Nov.

Revision ID: 228
Revises: 227
Create Date: 2026-11-02

One release row, so people are told at their next login. Nothing else changes.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "228"
down_revision = "227"
branch_labels = None
depends_on = None

VERSION = "v4.3-2-nov"
_NOTES = {
    "ae": "Your emails come tidied into paragraphs, and every email box says which address it sends from. Anyone on a deal at Demo scheduled or later only gets email from your beacon.li address. Write your signature in Settings. With Watchtower connected, the LinkedIn window can send for you. Prospects has By account and Add everyone, and you can override most sequence blockers with a reason. Accounts rows show who's been reached and how they answered, and your queue has Snooze on calls.",
    "sdr": "Your emails come tidied into paragraphs, and every email box says which address it sends from. Anyone on a deal at Demo scheduled or later only gets email from your beacon.li address. Write your signature in Settings. With Watchtower connected, the LinkedIn window can send for you. Prospects has By account and Add to a sequence on the list. Accounts rows show who's been reached and how they answered, and your queue has Snooze on calls.",
    "admin": "The Viewing control is at the top right of every page and holds as you move around. Prospects has By account for everyone, and AEs and admins can override most sequence blockers with a reason. Accounts rows show who's been reached and how they answered. Emails get a check on how they read, and anything on a deal at Demo scheduled or later goes from the rep's own address.",
    "annie": "Accounts rows now show who's been reached and how they answered, even with no campaign running. Why this status and Added are back on an account's page.",
}
_SIMULATIONS = {
    "rep-what-goes-out": ["ae", "sdr"],
    "rep-signature-test-mail": ["ae", "sdr"],
    "rep-linkedin-typed": ["ae", "sdr"],
    "prospects-by-account-add": ["ae", "sdr", "admin"],
    "prospects-override": ["ae", "admin"],
    "accounts-row-answers": ["ae", "sdr", "admin", "annie"],
    "my-day-snooze": ["ae", "sdr"],
    "admin-viewing-chip": ["admin"],
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Emails, LinkedIn, Prospects and more', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
