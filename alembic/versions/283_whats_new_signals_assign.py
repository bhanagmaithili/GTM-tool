"""What's new: signals go to the account's owners and their My day, Assign and Nudge on the Signals tab, Assign SDR in the Account Backlog, and every account on the intent watchlist (P0, 4 Nov).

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
    "More signals reach you. Any Sales Navigator or Signado signal at an account where you're the AE or SDR now comes to you, matched "
    "by the account's domain or its name (if two accounts share a name, it isn't guessed). Each one shows in My day as a task on the "
    "account to reach out while it's fresh, one at a time per account, as well as in Engage on LinkedIn. Every account you own now has "
    "its turn for an intent check too, not only those with a deal. Annie can also give you an account straight from Signals, with its "
    "prospects, and nudge you about a signal, which shows in your bell."
)
_ANNIE = (
    "Signals at accounts with an owner now go straight to that AE and SDR, matched by domain or name, and show in their My day. "
    "Unmatched holds only accounts nobody owns and companies we don't have, each with a suggested AE and SDR: the account's own, else "
    "whoever has the fewest from the backlog, and for the SDR, the one that AE works with most. Assign sets them on the account and sends "
    "the signal to them; a company we don't have is added first. Sent to owners shows this week's, matched or assigned, with Nudge to ring "
    "their bell. In the Account Backlog, Assign SDR sits next to Assign to AE, with a suggested SDR. Intent tracking now watches every "
    "account except Not a fit, DND and do not target ones: owned accounts with no deal are warm, unowned ones longtail, and longtail and "
    "clients are checked every 90 days (Settings). The nightly cap is unchanged, filled active first, then hot, warm, longtail, clients."
)
_NOTES = {"ae": _REP, "sdr": _REP, "annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"annie-signals-assign": ["annie", "admin"], "annie-backlog-assign-sdr": ["annie", "admin"], "rep-engage-on-linkedin": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Signals reach the account''s owners', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
