"""What's new: Partnerships analytics covers the whole partner funnel (Rakesh, 14 Nov).

Revision ID: 517
Revises: 516
Create Date: 2026-11-15

No schema change: a What's new row only. Group C's range is 521-522; Deploy renumbers in landing order, and this branch chains from the
current head (508) so its tests can run.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "517"
down_revision = "516"
branch_labels = None
depends_on = None

VERSION = "v5.30-p-funnel"
_PARTNER = (
    "Partnerships analytics now walks the whole partner funnel, in order. Accounts: partner accounts by status, tier, AE and SDR. Prospecting: people found, waiting, approved and rejected. "
    "Outreach: what partner campaigns sent and what came back by channel and rep, with the same Campaigns funnel as Sales and a drill-down to the people behind a number. Meetings: partner calendar meetings by AE "
    "(a meeting counts for the deal's AE, else the account's partner AE, else Unassigned). Deals: open deals per AE, days at each partner stage before moving on, and stuck deals past the stage's stall limit from Settings, Pipeline. "
    "Only partner rows are counted; Sales numbers are unchanged."
)
_NOTES = {"partner": _PARTNER, "admin": _PARTNER + " The Partner Plan target ($1.18M, 32 deals) is still fixed in code."}
_SIMULATIONS = {"partner-funnel-ae": ["partner"], "partner-funnel-sdr": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships analytics covers the whole funnel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
