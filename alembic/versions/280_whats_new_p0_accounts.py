"""What's new: the Accounts and Prospects P0 batch (Rakesh, 4 Nov).

Revision ID: 280
Revises: 279
Create Date: 2026-11-04

No schema change: a What's new row only. Not a fit from a rep (prospects, accounts, rep_not_a_fit), CEOs (prospects/ceo.py),
account owners always the prospect's (accounts/handover.py, the classic cascades), and older accounts into the backlog
(migration/older_backlog.py). Bulk Pause through Annie's review is My Day's.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "280"
down_revision = "279"
branch_labels = None
depends_on = None

VERSION = "v4.34-p0accounts"
_REP = (
    "Not a fit now asks: just this person, or the whole account, and why. A whole account goes to Annie, who reassigns or drops it; "
    "on Accounts you can pick several and use Mark not fit. It never ends a campaign: steps are held, and you stop campaigns with "
    "Pause. CEOs have their own view under Prospects and are never added to a campaign by themselves. A prospect's AE and SDR are "
    "the account's: change them on the account, and every prospect follows."
)
_ANNIE = (
    "Marked not a fit by reps: a new tab next to Older accounts to review, where you reassign an account (Not a fit undone, the new "
    "AE and SDR told) or drop it. Approving an older account keeps it in the Account Backlog as Prospecting underway; pick its AE "
    "and SDR there, and they get it, with every prospect, when prospecting finishes. Nudge tells an account's current owners to "
    "look again, without changing them."
)
_NOTES = {"ae": _REP, "sdr": _REP, "annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"rep-not-a-fit-choice": ["ae", "sdr"], "annie-p0-accounts": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Not a fit by person or account, CEOs, and owners from the account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
