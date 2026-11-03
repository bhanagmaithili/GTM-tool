"""Pipeline settings: the deal stages and everything keyed by them, saved together.

The classic Settings page saved the stages alone; their funnel step, stall
limit and win probability had no editor, and nothing kept those keyed maps in
step when a stage was added. Here one save writes the stages, the funnel
buckets, the stall limits, the probabilities and the stage rules in one
transaction, into the same ``workspace_settings`` columns and ``stage_rules``
picklist both apps read, so they keep agreeing.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Integer, column, func, insert, select, table, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.admin.fields import clean
from gtm.modules.admin.schemas import FlagGroupRead, PipelineRead, PipelineWrite, StageRead, StageWrite
from gtm.modules.deals import partner_stages
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.picklists import PicklistOption, PicklistRow, options, registered

ENTITY, RULES = "deal", "stage_rules"
FUNNEL_STEPS = ("tofu", "mofu", "bofu")
BUILT_IN = "backlog"
MAX_LABEL = 60
# One shade per design-system colour; ``tag_color`` maps each back to its colour.
HEX = {
    "gray": "#94a3b8", "blue": "#4f6ddf", "green": "#22c55e", "amber": "#f59e0b", "red": "#ef4444",
    "purple": "#8b5cf6", "pink": "#ec4899", "teal": "#14b8a6", "orange": "#f97316",
}  # fmt: skip

_settings = table(
    "workspace_settings",
    column("id", Integer), column("deal_stage_settings", JSON), column("deal_funnel_config", JSONB),
    column("analytics_settings", JSON), column("partner_stage_settings", JSON), column("partner_funnel_config", JSONB),
)  # fmt: skip


async def _row(session: AsyncSession) -> Any:
    return (await session.execute(select(_settings).where(_settings.c.id == 1))).first()


async def _counts(session: AsyncSession) -> dict[str, tuple[int, int]]:
    """Per stage: live deals, and deals in Trash."""
    live = func.count().filter(DealRecord.deleted_at.is_(None))
    trashed = func.count().filter(DealRecord.deleted_at.is_not(None))
    rows = await session.execute(select(DealRecord.stage, live, trashed).group_by(DealRecord.stage))
    return {stage: (n_live, n_trashed) for stage, n_live, n_trashed in rows.all()}


def _editable_flags() -> set[str]:
    return {flag for group in registered()[(ENTITY, RULES)].groups for flag in group.flags}


async def read(session: AsyncSession) -> PipelineRead:
    settings = await deal_stages.load(session)
    rules = {option.value: option for option in await options(session, ENTITY, RULES)}
    editable = _editable_flags()
    counts = await _counts(session)
    stages = []
    for stage in settings.stages:
        step = next((key for key in FUNNEL_STEPS if stage.id in settings.funnel[key]), None)
        flags = rules[stage.id].flags if stage.id in rules else {}
        n_live, n_trashed = counts.get(stage.id, (0, 0))
        stages.append(StageRead(
            id=stage.id, label=stage.label, group="closed" if stage.group == "closed" else "active", color=stage.color, funnel=step,
            stall_days=settings.stall_threshold(stage.id), probability=float(settings.probabilities.get(stage.id) or 0),
            rules={flag: True for flag, on in flags.items() if on and flag in editable},
            deals=n_live, trashed=n_trashed, built_in=stage.id == BUILT_IN,
        ))  # fmt: skip
    meta = registered()[(ENTITY, RULES)]
    groups = [FlagGroupRead(title=g.title, flags=g.flags, help=g.help, single=g.single, none=g.none, one_option=g.one_option) for g in meta.groups]
    return PipelineRead(stages=stages, rule_groups=groups)


def _new_id(label: str, taken: set[str], prefix: str = "") -> str:
    base = prefix + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "stage")
    value, n = base, 2
    while value in taken:
        value, n = f"{base}_{n}", n + 1
    return value


def _stages(incoming: list[StageWrite], current: list[deal_stages.Stage], prefix: str = "", reserved: frozenset[str] = frozenset()) -> list[tuple[StageWrite, dict[str, str]]]:
    """Each stage as it will be stored, paired with what was sent; ids only ever come from the server."""
    if not incoming:
        raise Unprocessable("Keep at least one stage.")
    known = {stage.id: stage for stage in current}
    taken: set[str] = set()
    result = []
    for stage in incoming:
        label = re.sub(r"^\d+\.", "", stage.label.strip()).strip()
        if not label:
            raise Unprocessable("Every stage needs a name.")
        if len(label) > MAX_LABEL:
            raise Unprocessable(f"“{label[:40]}” is too long: keep stage names under {MAX_LABEL} characters.")
        stage_id = (stage.id or "").strip()
        if stage_id and stage_id not in known:
            raise Unprocessable(f"“{label}” isn't a stage any more. Reload and try again.")
        stage_id = stage_id or _new_id(label, taken | set(known) | reserved, prefix)
        if stage_id in taken:
            raise Unprocessable(f"“{label}” is in the list twice.")
        taken.add(stage_id)
        old = known.get(stage_id)
        # A colour left as it was keeps its exact stored shade.
        shade = old.hex if old and old.color == stage.color else HEX[stage.color]
        result.append((stage, {"id": stage_id, "label": label, "group": stage.group, "color": shade}))
    return result


async def _refuse_removing_occupied(session: AsyncSession, removed: list[deal_stages.Stage]) -> None:
    counts = await _counts(session)
    held = []
    for stage in removed:
        n_live, n_trashed = counts.get(stage.id, (0, 0))
        if n_live + n_trashed:
            trash = f" ({n_trashed} in Trash)" if n_trashed else ""
            held.append(f"“{stage.label}” has {n_live + n_trashed} deal{'s' if n_live + n_trashed != 1 else ''}{trash}")
    if held:
        raise Conflict(f"{'; '.join(held)}. Move those deals to another stage first, then remove it.")


def _funnel(raw: Any, current: list[deal_stages.Stage], saved: list[tuple[StageWrite, dict[str, str]]], defaults: dict[str, list[str]]) -> dict[str, Any]:
    """Funnel steps as chosen; the Active and Inactive summary cards keep their stages, with new or regrouped ones following their group."""
    before = {stage.id: stage.group for stage in current}
    effective, _ = deal_stages.normalize_funnel(raw, list(before), defaults)
    ids = [stored["id"] for _, stored in saved]
    moved = {stored["id"] for _, stored in saved if before.get(stored["id"]) != stored["group"]}
    config = dict(raw) if isinstance(raw, dict) else {}
    for key in FUNNEL_STEPS:
        config[key] = [stored["id"] for stage, stored in saved if stage.funnel == key]
    for key, group in (("active", "active"), ("inactive", "closed")):
        kept = {stage_id for stage_id in effective[key] if stage_id in ids and stage_id not in moved}
        joined = {stored["id"] for _, stored in saved if stored["id"] in moved and stored["group"] == group}
        config[key] = [stage_id for stage_id in ids if stage_id in kept | joined]
    return config


def _analytics(raw: Any, saved: list[tuple[StageWrite, dict[str, str]]], removed: set[str], partner: bool) -> dict[str, Any]:
    analytics = dict(raw) if isinstance(raw, dict) else {}
    stall = dict(analytics.get("stuck_thresholds_days") or (partner_stages.DEFAULT_STALL_DAYS if partner else deal_stages.DEFAULT_STALL_DAYS))
    odds = {**(partner_stages.DEFAULT_PROBABILITIES if partner else deal_stages.DEFAULT_PROBABILITIES), **(analytics.get("stage_probabilities") or {})}
    for stage_id in removed:
        stall.pop(stage_id, None)
        odds.pop(stage_id, None)
    for stage, stored in saved:
        if stored["group"] == "active" and stage.stall_days:
            stall[stored["id"]] = stage.stall_days
        else:
            stall.pop(stored["id"], None)
        odds[stored["id"]] = round(stage.probability, 4)
    return {**analytics, "stuck_thresholds_days": stall, "stage_probabilities": odds}


async def _rules(session: AsyncSession, saved: list[tuple[StageWrite, dict[str, str]]], removed: set[str]) -> list[PicklistOption]:
    """One rule set per stage; rules for ids that aren't stages stay as they were, those of removed stages go."""
    current = await options(session, ENTITY, RULES)
    before = {option.value: option for option in current}
    ids = {stored["id"] for _, stored in saved}
    incoming = [
        PicklistOption(value=stored["id"], label=stored["label"], color=stage.color, hint=before[stored["id"]].hint if stored["id"] in before else None,
                       flags={flag: True for flag, on in stage.rules.items() if on})
        for stage, stored in saved
    ]  # fmt: skip
    incoming += [option for option in current if option.value not in ids and option.value not in removed]
    return clean(registered()[(ENTITY, RULES)], current, incoming)


async def save(session: AsyncSession, body: PipelineWrite, actor_id: uuid.UUID) -> PipelineRead:
    """Saves the pipeline of the workspace the request is in (spec 46.5): the partner one keeps its own columns."""
    row = await _row(session)
    partner = workspace.current(session) == workspace.PARTNER
    stage_column, funnel_column = ("partner_stage_settings", "partner_funnel_config") if partner else ("deal_stage_settings", "deal_funnel_config")
    defaults = (partner_stages.DEFAULT_STAGES, partner_stages.DEFAULT_FUNNEL) if partner else (deal_stages.DEFAULT_STAGES, deal_stages.DEFAULT_FUNNEL)
    current = deal_stages.normalize_stages(getattr(row, stage_column) if row else None, defaults[0])
    # A new partner stage's id starts p_ too, so it can never be read as a sales stage.
    saved = _stages(body.stages, current, "p_" if partner else "", frozenset() if partner else frozenset(await partner_stages.ids(session)))
    ids = {stored["id"] for _, stored in saved}
    removed = [stage for stage in current if stage.id not in ids]
    if any(stage.id == BUILT_IN for stage in removed):
        raise Unprocessable("Backlog can't be removed: the app keeps it.")
    await _refuse_removing_occupied(session, removed)
    removed_ids = {stage.id for stage in removed}
    rules = await _rules(session, saved, removed_ids)
    funnel = _funnel(getattr(row, funnel_column) if row else None, current, saved, defaults[1])
    values: dict[str, Any] = {stage_column: [stored for _, stored in saved], funnel_column: funnel}
    if partner:
        funnel.update(_analytics(funnel, saved, removed_ids, partner))
    else:
        values["analytics_settings"] = _analytics(row.analytics_settings if row else None, saved, removed_ids, partner)
    if row is None:
        await session.execute(insert(_settings).values(id=1, **values))
    else:
        await session.execute(update(_settings).where(_settings.c.id == 1).values(**values))
    stored_rules = [option.model_dump() for option in rules]
    rules_row = await session.get(PicklistRow, (ENTITY, RULES))
    now = datetime.now(timezone.utc)
    if rules_row is None:
        session.add(PicklistRow(entity=ENTITY, field=RULES, options=stored_rules, updated_by_id=actor_id, updated_at=now))
    else:
        rules_row.options, rules_row.updated_by_id, rules_row.updated_at = stored_rules, actor_id, now
    await session.commit()
    return await read(session)
