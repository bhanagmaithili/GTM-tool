"""What's new: Assign with a suggested AE and SDR and Nudge on the Signals tab, and Assign SDR in the Account Backlog (P0, 4 Nov).

Revision ID: 283
Revises: 282
Create Date: 2026-11-04

No schema change: a What's new row only. The rules are watchtower/triage.py and sourcing/owner_suggestions.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "283"
down_revision = "282"
branch_labels = None
depends_on = None

VERSION = "v4.33-signals"
_REP = (
    "Annie can now give you an account straight from Signals in Sales Sourcing: when she assigns a signal's account to you, as its AE "
    "or SDR, the account and its prospects become yours and the signal arrives in My day's Engage on LinkedIn. She can also nudge you "
    "about a signal she assigned, which shows in your bell. More Sales Navigator signals reach you too: any signal at an account where "
    "you're the AE or SDR now comes to you, matched by the account's domain or its name. If two accounts share a name, it isn't guessed."
)
_ANNIE = (
    "On Signals, each signal waiting for you shows a suggested AE and SDR: the account's own, else whoever has the fewest from the backlog, "
    "and for the SDR, the one that AE works with most. Assign sets them on the account, with the suggested ones picked to start with, and "
    "sends the signal to them. A company we don't have is added first, as Add as account does. Signals at accounts with an owner now go straight to "
    "that AE and SDR, matched by domain or name, so Unmatched holds only accounts nobody owns and companies we don't have. Sent to owners "
    "shows this week's, matched or assigned, with Nudge to ring their bell. In the Account Backlog, Assign SDR sits next to Assign to AE, with a suggested SDR."
)
_NOTES = {"ae": _REP, "sdr": _REP, "annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"annie-signals-assign": ["annie", "admin"], "annie-backlog-assign-sdr": ["annie", "admin"], "rep-engage-on-linkedin": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Assign signals to an AE and SDR', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
