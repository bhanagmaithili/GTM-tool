"""What a deal needs to move forward, and whether it has it.

Each stage asks for a level on some items (Settings → Pipeline → Stage rules). Stages add up: entering a stage asks what
it and every open stage before it ask, each item at the highest level any of them names. An item passes when the AE's own
level reaches it and Beacon AI's latest read of the deal's notes backs that level. A read made before the AE last wrote
on an item doesn't count for it: the notes have changed, so they're read again. Only the AE sets a level; nothing here
writes one.

Moving backward, into a closed stage, or to the stage the deal's on needs nothing. Neither does the CRM's own move to
Demo done; a deal moved that way is simply pending until its AE catches up.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import DISCOVERY_HELD_STAGE, DISCOVERY_STAGE, FIRST_DEAL_STAGE, HELD_STAGES, NO_MOMENTUM_STAGES
from gtm.modules.deals import meddpicc
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.vocabulary import ENTITY, GATED_FIELDS, LEVEL_SUFFIX, MEDDPICC_DIMENSIONS, gate_flag
from gtm.platform.picklists import PicklistOption, options

EVIDENCE_KEY = "meddpicc_evidence"
State = Literal["ok", "level", "unread", "notes"]
LABELS = {dimension.value: dimension.label for dimension in MEDDPICC_DIMENSIONS}
LEVEL_NAMES = ("Not started", "Identified", "Validated", "Confirmed")

DISCOVERY_STAGES = (DISCOVERY_STAGE, DISCOVERY_HELD_STAGE)


@dataclass(frozen=True)
class Gates:
    """The workspace's stage rules and its open stages in pipeline order, read once per request or run."""

    rules: Mapping[str, Mapping[str, bool]]
    order: list[str]
    closed: frozenset[str]
    labels: Mapping[str, str]

    def label(self, stage: str) -> str:
        return self.labels.get(stage, stage)

    def watched(self, stage: str) -> bool:
        """After Demo scheduled and before Closed Won: the deals whose AEs are reminded."""
        return stage in self.order and stage not in {*NO_MOMENTUM_STAGES, FIRST_DEAL_STAGE} and (
            stage in HELD_STAGES or FIRST_DEAL_STAGE not in self.order or self.order.index(stage) > self.order.index(FIRST_DEAL_STAGE)
        )


@dataclass(frozen=True)
class Check:
    """One item a stage asks for: what it needs, what the AE says, and what the notes back."""

    key: str
    label: str
    needed: int
    level: int
    supports: int | None
    why: str | None
    state: State

    @property
    def ok(self) -> bool:
        return self.state == "ok"

    def problem(self) -> str:
        """What's short, in a few words: "Champion: Validated needed, you have Identified"."""
        need = LEVEL_NAMES[self.needed]
        if self.state == "level":
            return f"{self.label}: {need} needed, you have {LEVEL_NAMES[self.level]}"
        if self.state == "unread":
            return f"{self.label}: {need} needed, the notes haven't been read yet"
        return f"{self.label}: {need} needed, the notes back {LEVEL_NAMES[self.supports or 0]}"


def build(pipeline: pipeline_settings.PipelineSettings, stage_rules: list[PicklistOption]) -> Gates:
    order = [stage.id for stage in pipeline.stages if stage.id not in pipeline.closed_ids]
    return Gates(rules={option.value: option.flags for option in stage_rules}, order=order, closed=frozenset(pipeline.closed_ids), labels={stage.id: stage.label for stage in pipeline.stages})


async def load(session: AsyncSession) -> Gates:
    return build(await pipeline_settings.load(session), await options(session, ENTITY, "stage_rules"))


def level_asked(flags: Mapping[str, bool], field: str) -> int:
    return max((level for level in LEVEL_SUFFIX if flags.get(gate_flag(field, level))), default=0)


def needs(gates: Gates, stage: str) -> dict[str, int]:
    """Every item entering ``stage`` asks for, at the highest level it or an earlier open stage names."""
    reached = gates.order[: gates.order.index(stage) + 1] if stage in gates.order else [stage]
    if stage == FIRST_DEAL_STAGE:  # a booked demo asks what it always asked: not what Discovery done asks, which sits before it in the list
        reached = [step for step in reached if step not in DISCOVERY_STAGES]
    found: dict[str, int] = {}
    for step in reached:
        for field in GATED_FIELDS:
            if asked := level_asked(gates.rules.get(step, {}), field):
                found[field] = max(found.get(field, 0), asked)
    return {field: found[field] for field in GATED_FIELDS if field in found}


def exempt(gates: Gates, from_stage: str | None, to_stage: str) -> bool:
    """Nothing is asked of a move backward, into a closed stage, or to where the deal already is."""
    if to_stage == from_stage or to_stage in gates.closed or to_stage not in gates.order:
        return True
    return from_stage in gates.order and gates.order.index(to_stage) < gates.order.index(from_stage)


def levels_of(qualification: Any) -> dict[str, int]:
    data = meddpicc.as_object(qualification)
    stored = data.get("meddpicc") if isinstance(data.get("meddpicc"), dict) else {}
    return {field: meddpicc.level(stored.get(field)) for field in GATED_FIELDS}


def notes_of(qualification: Any) -> dict[str, dict[str, Any]]:
    data = meddpicc.as_object(qualification)
    stored = data.get("meddpicc_details") if isinstance(data.get("meddpicc_details"), dict) else {}
    return {field: dict(stored[field]) for field in GATED_FIELDS if isinstance(stored.get(field), dict)}


def read_of(qualification: Any) -> tuple[datetime | None, dict[str, dict[str, Any]]]:
    """Beacon AI's latest read of the notes: when it ran, and per item the level they back and why."""
    data = meddpicc.as_object(qualification)
    stored = data.get(EVIDENCE_KEY) if isinstance(data.get(EVIDENCE_KEY), dict) else {}
    items = stored.get("items") if isinstance(stored.get("items"), dict) else {}
    return meddpicc.evidence_updated_at({"updated_at": stored.get("read_at")}), {key: value for key, value in items.items() if isinstance(value, dict)}


def check(qualification: Any, wanted: Mapping[str, int]) -> list[Check]:
    levels, notes = levels_of(qualification), notes_of(qualification)
    read_at, items = read_of(qualification)
    out = []
    for field, needed in wanted.items():
        written = meddpicc.evidence_updated_at(notes.get(field))
        fresh = read_at is not None and (written is None or written <= read_at)
        # An item a saved read says nothing about hasn't been read: never "the notes back Not started" (ABBYY, 4 Nov).
        item = items.get(field) if fresh and isinstance(items.get(field), dict) else {}
        supports = meddpicc.level(item.get("supports")) if item else None
        why = item.get("why") if isinstance(item.get("why"), str) else None
        if levels[field] < needed:
            state: State = "level"
        elif supports is None:
            state = "unread"
        elif supports < needed:
            state = "notes"
        else:
            state = "ok"
        out.append(Check(field, LABELS.get(field, field), needed, levels[field], supports, why, state))
    return out


def shortfalls(qualification: Any, gates: Gates, from_stage: str | None, to_stage: str) -> list[Check]:
    """What stands in the way of this move; empty when it may go."""
    if exempt(gates, from_stage, to_stage):
        return []
    return [item for item in check(qualification, needs(gates, to_stage)) if not item.ok]


def pending(qualification: Any, gates: Gates, stage: str) -> list[Check]:
    """What the deal's own stage, and those before it, ask for that it doesn't have yet. Only for the deals AEs are reminded about."""
    if not gates.watched(stage):
        return []
    return [item for item in check(qualification, needs(gates, stage)) if not item.ok]


def complete(qualification: Any) -> bool:
    """The latest read says something on every item. One saved before reads were checked may not, and is read again."""
    return set(GATED_FIELDS) <= set(read_of(qualification)[1])


def stale(qualification: Any) -> bool:
    """The AE has written on an item since the last read, or there's never been one."""
    read_at, _ = read_of(qualification)
    if read_at is None or not complete(qualification):
        return True
    return any((written := meddpicc.evidence_updated_at(detail)) is not None and written > read_at for detail in notes_of(qualification).values())
