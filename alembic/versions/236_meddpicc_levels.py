"""MEDDPICC levels per stage, the Head of Sales' requests, and What's new for them.

Revision ID: 236
Revises: 235
Create Date: 2026-11-03

- A new table, deal_stage_requests: a move short of what its stage asks, and what the Head of Sales said.
- A new column, deal_cycle_settings.meddpicc_digest_on: the morning the MEDDPICC reminder last went.
- The workspace's saved stage rules take the levels the Head of Sales approved (MEDDPICC levels and stage rules, 2 Nov
  2026) on the seven stages from Demo done to Workshop/MSA: each of those stages' old MEDDPICC ticks make way for its
  levels. Nothing else in the rules changes, and a workspace still on the built-in rules gets them from the code.
- The old one-deal-at-a-time "Update MEDDPICC" bells still open are put away: the morning's MEDDPICC pending lists the
  same deals, so reps get one reminder, not two.
- One release row, with simulations for AEs and for the Head of Sales and admins.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "236"
down_revision = "235"
branch_labels = None
depends_on = None

_ITEMS = ("metrics", "economic_buyer", "decision_criteria", "decision_process", "paper_process", "identify_pain", "champion", "competition", "compelling_event", "budget")
_SUFFIX = {1: "", 2: "_validated", 3: "_confirmed"}
_LEVELS = {
    "demo_done": {"identify_pain": 1},
    "qualified_lead": {"identify_pain": 2, "competition": 1},
    "poc_agreed": {"metrics": 2, "champion": 1, "economic_buyer": 1, "compelling_event": 3, "budget": 2},
    "poc_wip": {"champion": 2, "economic_buyer": 2, "decision_criteria": 2},
    "poc_done": {"decision_process": 2, "decision_criteria": 2, "budget": 3},
    "commercial_negotiation": {"economic_buyer": 3, "champion": 3, "paper_process": 1},
    "msa_review": {"paper_process": 2, "decision_process": 3},
}
# What the rules asked before, for the way back.
_BEFORE = {
    "qualified_lead": ("identify_pain", "competition"),
    "poc_agreed": ("metrics", "champion"),
    "poc_wip": ("economic_buyer", "decision_criteria"),
    "poc_done": ("decision_process",),
    "commercial_negotiation": ("paper_process",),
}
_GATES = {f"gate_{item}{suffix}" for item in _ITEMS for suffix in _SUFFIX.values()}

VERSION = "v4.4-meddpicc"
_AE = (
    "Moving a deal forward now needs its MEDDPICC: each stage asks for a level on some items (Identified, Validated or Confirmed), and Beacon AI checks your notes, "
    "calls and the buyer's emails back that level. You set the level; it never does. Hover a level on the MEDDPICC tab to see what it means. When a move falls short, "
    "the dialog says what's missing: fix it there, or ask the Head of Sales to let it through. Each morning, MEDDPICC pending lists your deals that are behind, and "
    "Pipeline has a MEDDPICC pending filter. Compelling Event and Budget are new on the tab: stages ask for them, but the score doesn't count them."
)
_ADMIN = (
    "Settings → Pipeline → Stage rules now sets a level per MEDDPICC item for each stage, from Not asked to Confirmed, and stages add up. They're set to the Head of "
    "Sales' table. What each level means is in Settings → Fields & options → MEDDPICC level definitions; Beacon AI reads the notes against it. When an AE asks to move "
    "a deal that's short, the Head of Sales gets a bell and an email, and approves (the deal moves) or declines with what to do first, on the deal's MEDDPICC tab. "
    "The Head of Sales and admins don't ask: they Move anyway, with a reason. Pipeline has a Waiting on Head of Sales filter. The forecast hasn't changed."
)
_NOTES = {"ae": _AE, "admin": _ADMIN}
_SIMULATIONS = {"rep-meddpicc-move": ["ae"], "admin-meddpicc-approve": ["admin"]}


def _set_rules(connection, change) -> None:
    row = connection.execute(sa.text("SELECT options FROM picklists WHERE entity = 'deal' AND field = 'stage_rules'")).first()
    if row is None:
        return
    options = []
    for option in row.options or []:
        if isinstance(option, dict) and option.get("value") in _LEVELS:
            flags = {key: on for key, on in (option.get("flags") or {}).items() if key not in _GATES}
            option = {**option, "flags": {**flags, **change(option["value"])}}
        options.append(option)
    connection.execute(sa.text("UPDATE picklists SET options = CAST(:options AS jsonb), updated_at = now() WHERE entity = 'deal' AND field = 'stage_rules'"), {"options": json.dumps(options)})


def upgrade() -> None:
    op.create_table(
        "deal_stage_requests",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), sa.ForeignKey("deals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_stage", sa.String(64), nullable=False),
        sa.Column("to_stage", sa.String(64), nullable=False),
        sa.Column("missing", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="waiting"),
        sa.Column("decided_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_deal_stage_requests_deal_status", "deal_stage_requests", ["deal_id", "status"])
    op.add_column("deal_cycle_settings", sa.Column("meddpicc_digest_on", sa.Date(), nullable=True))
    connection = op.get_bind()
    _set_rules(connection, lambda stage: {f"gate_{item}{_SUFFIX[level]}": True for item, level in _LEVELS[stage].items()})
    connection.execute(sa.text("UPDATE notifications SET dismissed_at = timezone('utc', now()), updated_at = timezone('utc', now()) WHERE type = 'meddpicc_behind' AND dismissed_at IS NULL"))
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'MEDDPICC levels for moving deals', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    connection.execute(sa.text("DELETE FROM notifications WHERE type IN ('meddpicc_pending', 'meddpicc_request', 'meddpicc_request_answered')"))
    _set_rules(connection, lambda stage: {f"gate_{item}": True for item in _BEFORE.get(stage, ())})
    op.drop_column("deal_cycle_settings", "meddpicc_digest_on")
    op.drop_index("ix_deal_stage_requests_deal_status", table_name="deal_stage_requests")
    op.drop_table("deal_stage_requests")
