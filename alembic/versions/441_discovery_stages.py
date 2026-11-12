"""Two deal stages before Demo scheduled: Discovery scheduled and Discovery done (Rakesh, 12 Nov 2026).

Revision ID: 441
Revises: 440
Create Date: 2026-11-12

The stage list is data (``workspace_settings.deal_stage_settings``, edited in Settings > Pipeline), so the two stages are added to the
stored list here, by id and idempotently, and existing deals are not touched. What it writes, when the stored value exists (a missing
or empty value is left alone, so the code defaults, which already carry the stages, apply):

- ``workspace_settings.deal_stage_settings``: ``discovery_scheduled`` and ``discovery_done`` (DISCOVERY SCHEDULED, DISCOVERY DONE, group
  active) immediately before the first of ``demo_scheduled`` / ``demo_done`` in the list, else after ``reprospect``, else first.
- ``workspace_settings.deal_funnel_config``: the same two ids in ``active`` (same place), and in ``tofu`` when that bucket holds Demo
  scheduled or Demo done.
- ``workspace_settings.analytics_settings``: stuck limit 7 days for ``discovery_done`` (as Demo done), probability 0 for both, and the
  conversion steps Reprospect > Discovery scheduled > Discovery done > Demo scheduled, each only when that setting is stored.
- ``picklists`` ``deal`` / ``stage_rules`` when stored: ``discovery_done`` is a copy of the stored Demo done rule (same gate, same
  everything), ``discovery_scheduled`` of the stored Demo scheduled rule if there is one.

Nothing else changes: no deal, stage history, task or campaign row.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "441"
down_revision = "440"
branch_labels = None
depends_on = None

NEW = ("discovery_scheduled", "discovery_done")
LABELS = {"discovery_scheduled": "DISCOVERY SCHEDULED", "discovery_done": "DISCOVERY DONE"}
COLORS = {"discovery_scheduled": "#7c8cf0", "discovery_done": "#4f7ae0"}
ANCHORS = ("demo_scheduled", "demo_done")
VERSION = "v4.89-discovery"
_AE = "The pipeline has two new stages before Demo scheduled: Discovery scheduled and Discovery done. A meeting booked as a discovery meeting starts a deal at Discovery scheduled; a demo starts it at Demo scheduled as before. Discovery done asks for what Demo done asks (the same MEDDPICC level and the value), and a deal can move from Discovery scheduled straight to Demo done. Demo held in the funnel counts Discovery done too. Your existing deals stay where they are."
_SDR = _AE + " A deal at a discovery stage holds only the people on the call who were added to the deal from other reps' campaigns, not the whole account; a person on the invite who was never added to the deal is not held."
_ADMIN = _SDR + " Settings > Pipeline lists the two stages and Stage rules has a row for Discovery done copied from Demo done; probability and stall days follow the stages next to them."
_NOTES = {"ae": _AE, "sdr": _SDR, "admin": _ADMIN}
_SIMULATIONS = {"pipeline-discovery-stages": ["ae", "sdr", "admin"]}


def _id(item):
    return item.get("id") if isinstance(item, dict) else item


def _place(items: list, new_items: list) -> list:
    """The new items, by id and once, before the first anchor (else after Reprospect, else first)."""
    present = {_id(item) for item in items}
    missing = [item for item in new_items if _id(item) not in present]
    if not missing:
        return items
    ids = [_id(item) for item in items]
    at = next((ids.index(anchor) for anchor in ANCHORS if anchor in ids), None)
    if at is None:
        at = ids.index("reprospect") + 1 if "reprospect" in ids else 0
    return [*items[:at], *missing, *items[at:]]


def _stage(stage_id: str) -> dict:
    return {"id": stage_id, "label": LABELS[stage_id], "group": "active", "color": COLORS[stage_id]}


def _column_type(connection, column: str) -> str:
    return connection.execute(sa.text(f"SELECT pg_typeof({column})::text FROM workspace_settings WHERE id = 1")).scalar() or "json"


def _write(connection, column: str, value) -> None:
    kind = _column_type(connection, column)
    connection.execute(sa.text(f"UPDATE workspace_settings SET {column} = CAST(:v AS {kind}) WHERE id = 1"), {"v": json.dumps(value)})


def _settings(connection) -> None:
    row = connection.execute(sa.text("SELECT deal_stage_settings, deal_funnel_config, analytics_settings FROM workspace_settings WHERE id = 1")).first()
    if row is None:
        return
    stages, funnel, analytics = row
    if isinstance(stages, list) and stages:
        _write(connection, "deal_stage_settings", _place(stages, [_stage(stage_id) for stage_id in NEW]))
    if isinstance(funnel, dict) and funnel:
        funnel = dict(funnel)
        if isinstance(funnel.get("active"), list) and funnel["active"]:
            funnel["active"] = _place(funnel["active"], list(NEW))
        if isinstance(funnel.get("tofu"), list) and any(anchor in funnel["tofu"] for anchor in ANCHORS):
            funnel["tofu"] = _place(funnel["tofu"], list(NEW))
        _write(connection, "deal_funnel_config", funnel)
    if isinstance(analytics, dict) and analytics:
        analytics = dict(analytics)
        stuck = analytics.get("stuck_thresholds_days")
        if isinstance(stuck, dict):
            analytics["stuck_thresholds_days"] = {**stuck, **({"discovery_done": stuck.get("demo_done", 7)} if "discovery_done" not in stuck else {})}
        odds = analytics.get("stage_probabilities")
        if isinstance(odds, dict):
            analytics["stage_probabilities"] = {**{stage_id: 0.0 for stage_id in NEW if stage_id not in odds}, **odds}
        steps = analytics.get("conversion_transitions")
        if isinstance(steps, list):
            wanted = [{"from": "reprospect", "to": "discovery_scheduled"}, {"from": "discovery_scheduled", "to": "discovery_done"}, {"from": "discovery_done", "to": "demo_scheduled"}]
            missing = [step for step in wanted if step not in steps]
            at = next((i for i, step in enumerate(steps) if isinstance(step, dict) and step.get("from") == "reprospect" and step.get("to") == "demo_scheduled"), len(steps))
            analytics["conversion_transitions"] = [*steps[:at], *missing, *steps[at:]]
        _write(connection, "analytics_settings", analytics)


def _rules(connection) -> None:
    row = connection.execute(sa.text("SELECT options FROM picklists WHERE entity = 'deal' AND field = 'stage_rules'")).first()
    if row is None or not isinstance(row.options, list):
        return
    options = list(row.options)
    by_value = {_id_of(option): option for option in options if isinstance(option, dict)}
    additions = []
    for new, like in (("discovery_scheduled", "demo_scheduled"), ("discovery_done", "demo_done")):
        if new not in by_value and like in by_value:
            additions.append({**by_value[like], "value": new, "label": new.replace("_", " ").title()})
    if not additions:
        return
    ids = [_id_of(option) for option in options]
    at = next((ids.index(anchor) for anchor in ANCHORS if anchor in ids), len(options))
    options = [*options[:at], *additions, *options[at:]]
    connection.execute(sa.text("UPDATE picklists SET options = CAST(:options AS jsonb), updated_at = now() WHERE entity = 'deal' AND field = 'stage_rules'"), {"options": json.dumps(options)})


def _id_of(option) -> str | None:
    return option.get("value") if isinstance(option, dict) else None


def upgrade() -> None:
    connection = op.get_bind()
    _settings(connection)
    _rules(connection)
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Discovery scheduled and Discovery done stages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    """Takes only the What's new row back: an admin may already have moved deals into the stages, so the stored list keeps them."""
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
