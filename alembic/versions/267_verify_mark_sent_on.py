"""Switch on Mark sent checked by Watchtower (257), and What's new for it.

Revision ID: 267
Revises: 266
Create Date: 2026-11-04

Rakesh, 4 Nov ("yes to both"): on once B2 is live and Watchtower 0.3.6 is the minimum. It merges one key into the LinkedIn sending
settings and leaves every other key as it is; with no settings row yet, it adds one holding only that key. Downgrade takes the key out.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "267"
down_revision = "266"
branch_labels = None
depends_on = None

VERSION = "v4.30-verify"
_REPS = (
    "On a LinkedIn step you already sent yourself, press Mark sent, with a note if you like. Watchtower checks LinkedIn before the campaign "
    "moves on, and the card shows Checking until it does. If Watchtower can't find it, the card comes back to you with why. "
    "The check never sends anything."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": "Mark sent on LinkedIn is now checked by Watchtower. On LinkedIn sending, each rep's \"marked sent but not found\" count covers these checks too.",
}
_SIMULATIONS = {"rep-linkedin-mark-sent-checked": ["ae", "sdr"]}
# Shared with tests/gtm/test_gtm_verify_switch_on.py, which runs these on the test database.
SWITCH_ON = sa.text(
    "INSERT INTO linkedin_send_settings (id, settings) VALUES (1, CAST(:on AS jsonb)) "
    "ON CONFLICT (id) DO UPDATE SET settings = COALESCE(linkedin_send_settings.settings, '{}'::jsonb) || EXCLUDED.settings"
).bindparams(on=json.dumps({"verify_mark_sent": True}))
SWITCH_OFF = sa.text("UPDATE linkedin_send_settings SET settings = settings - 'verify_mark_sent' WHERE id = 1")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(SWITCH_ON)
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn Mark sent, checked by Watchtower', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(SWITCH_OFF)
