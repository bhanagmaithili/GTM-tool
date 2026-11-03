"""Partnerships' own Agent Studio jobs (spec 46.12), and M5 targets in Partner sourcing (46.6).

Revision ID: 258
Revises: 255
Create Date: 2026-11-04

- The partner.* slots that weren't there yet, with their Studio IDs, all OFF: nothing runs or spends credits until an
  admin pastes a workflow's webhook and turns it on in Settings > Agents & Workflows (Rakesh, 4 Nov). partner.research
  is already there with its webhook, and stays as it is.
- ``sourcing_accounts.motion`` may hold M5: partner research sends some targets back as M5.

Revises 255 for now; whoever merges re-points ``down_revision`` at main's single head, so the chain keeps one head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "258"
down_revision = "255"
branch_labels = None
depends_on = None

VERSION = "v4.25-p-sourcing"
_NOTES = {
    "partner": (
        "Partner sourcing now runs end to end in Partnerships. Its review card shows what research found: the kind of partner, the platforms it "
        "implements with its tier and certified people, and its practice. Approve a partner to the partner backlog, then assign it to someone on "
        "the partnerships team: it becomes a partner account with them as its partner AE, and what research found becomes its tags. M5 partners "
        "land here too."
    ),
    "admin": (
        "Settings > Agents & Workflows has a Partnerships group with each partner job. They're all off: paste a workflow's webhook, or check an "
        "agent's ID, then turn it on. Until partner prospecting is on, assigning a partner doesn't look for its people. Anyone reviewing Account "
        "Research who works in Partnerships can route a partner there, and a Marketing Inbound account's menu has Route to Partnerships."
    ),
    "annie": (
        "When an account in Account Research is a partner, not a customer, open Ignore's menu and choose \"It's a partner: route to Partnerships\". "
        "It goes to Partner sourcing with its research, and its sales row closes as routed. Nothing on the sales side is undone."
    ),
}
_SIMULATIONS = {"partner-sourcing-review": ["partner"], "route-to-partnerships": ["annie", "admin"]}

# key, kind, Studio ID (46.12)
SLOTS = (
    ("partner.rework", "agent", "6ae95d1332d1d73c0ddddbbf"),
    ("partner.prospecting", "workflow", "6ae95d936c5ef4080035e14f"),
    ("partner.intent", "workflow", "6ae95dcf3b3f545cf6879a33"),
    ("partner.outreach_drafter", "agent", "6ae95de9d096b5b21f3da601"),
    ("partner.reply_agent", "agent", "6ae95de9d096b5b21f3da62a"),
    ("partner.deal_cycle", "workflow", "6ae95e1b1ff8201f0786a17d"),
    ("partner.deal_cycle.single", "agent", "6ae95e08d9d5c3ee54773c75"),
)


def upgrade() -> None:
    bind = op.get_bind()
    for key, kind, studio_id in SLOTS:
        bind.execute(
            sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, :kind, :id, false, '') ON CONFLICT (key) DO NOTHING"),
            {"key": key, "kind": kind, "id": studio_id},
        )
    op.drop_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", type_="check")
    op.create_check_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", "motion IN ('M1', 'M2', 'M3', 'M4', 'M5')")
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner sourcing in Partnerships', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "sims": json.dumps(list(_SIMULATIONS)), "who": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    # An M5 row is a partner row: it reads as M3 again, the motion that ran it.
    op.execute("UPDATE sourcing_accounts SET motion = 'M3' WHERE motion = 'M5'")
    op.drop_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", type_="check")
    op.create_check_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", "motion IN ('M1', 'M2', 'M3', 'M4')")
    op.get_bind().execute(
        sa.text("DELETE FROM studio_job_slots WHERE key = ANY(:keys) AND webhook_sealed IS NULL AND NOT enabled"), {"keys": [key for key, _, _ in SLOTS]}
    )
