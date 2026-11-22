"""Agent mode (Phase 1): ONE admin switch per channel, Test (stub) or Live agents, and the agents each channel uses when it is Live. No agent name lives in code.

The agents a step may name are the CRM's own job slots: every ENABLED Studio job slot whose key starts with ``marketing.agent.`` (its suffix is the agent's name, its label a plain Title Case of that suffix) plus the built-in
stub that answers inside the CRM at no cost. The DEFAULTS (which slot does the research, the draft, the check and the packaging for each channel) are an admin-editable setting in the existing Marketing settings map
(``content_agent_defaults``, no table, no migration); ``SEED`` below is only the starting data a saved setting overrides. Live fills the template's agent steps from that setting; Test puts them back on the stub.
Switching to Live is refused, with the reason, unless the template names a sales motion, every agent it would use is an enabled, ready slot AND the new-flow spend cap is above 0. Nothing here switches by itself, calls
Studio, sends, posts or spends.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from gtm.platform.errors import Unprocessable

STUB = "stub (test)"
SLOT_PREFIX = "marketing.agent."
KEY = "content_agent_defaults"
ROLES = ("research", "draft", "checker", "package")
ROLE_LABELS = {"research": "Research or find threads", "draft": "Draft", "checker": "Checker (review step)", "package": "Packager (publish step)"}

_LONG = {"research": "research", "draft": "longform", "checker": "checker", "package": "framer-packager"}
_LINKEDIN = {"research": None, "draft": "social-drafter", "checker": "checker-short-formats", "package": "linkedin-packager"}
_COMMUNITY = {"research": None, "draft": "community-answer", "checker": "checker-short-formats", "package": None}
_VIDEO = {"research": None, "draft": "script-drafter", "checker": "checker-short-formats", "package": None}
# Research: the long-form channels name the v2 Research agent (v2_research.py, content_plan/research_agent.py); the community channels' Find threads is not that workflow, so it stays the test agent. The starting data (Reqs' table), keyed by the registry channel name. A saved setting overrides it; it is data, not logic. A channel not listed has no live agents.
SEED: dict[str, dict[str, str | None]] = {
    "Blog articles": _LONG, "Pillar pages": _LONG, "Comparison pages": _LONG, "Case studies": _LONG,
    "LinkedIn company page": _LINKEDIN, "Founder and leader posts": _LINKEDIN,
    "Employee share kit": {"research": None, "draft": "social-drafter", "checker": "checker-short-formats", "package": "internal-chat-packager"},
    "Newsletter": {"research": None, "draft": "email-drafter", "checker": "checker-short-formats", "package": "brevo-packager"},
    "YouTube": _VIDEO, "Prebuilt demo videos": _VIDEO,
    "AI answers (AEO)": {"research": None, "draft": "ai-answer", "checker": "checker-short-formats", "package": None},  # Studio's 'Mkt v2 AI Answer' (a short answer, not long-form), the short-format checker, published by hand; Gap analysis and Track results are automatic
    "Community answers": _COMMUNITY, "Reddit and communities": _COMMUNITY,
}
_MOTION = re.compile(r"(?<![A-Za-z0-9])M[1-5](?![A-Za-z0-9])", re.IGNORECASE)


@dataclass(frozen=True)
class Plan:
    research: str | None
    draft: str | None
    checker: str | None
    package: str | None


def has_sales_motion(text: str | None) -> bool:
    """True when the template's Motion names a sales motion M1 to M5 (the Brief agent reads it and refuses to start without one)."""
    return bool(_MOTION.search(text or ""))


def label_of(suffix: str) -> str:
    return suffix.replace("-", " ").replace("_", " ").title()


def names_of(plan: Plan) -> list[str]:
    return [n for n in (plan.research, plan.draft, plan.checker, plan.package) if n]


async def _slots(session: AsyncSession) -> dict[str, Any]:
    from gtm.modules.sourcing.models import StudioJobSlotRecord  # noqa: PLC0415 - kept out of module load

    rows = (await session.scalars(select(StudioJobSlotRecord).where(StudioJobSlotRecord.key.like(f"{SLOT_PREFIX}%")).order_by(StudioJobSlotRecord.key))).all()
    return {r.key[len(SLOT_PREFIX):]: r for r in rows}


async def options(session: AsyncSession) -> list[dict[str, Any]]:
    """Every agent a step may name: {value, label, selectable, reason}. The stub is always selectable; a Studio agent is offered only while its slot is enabled, and selectable when it is also ready (has its Studio id)."""
    out: list[dict[str, Any]] = [{"value": STUB, "label": "Stub agent (test only: answers inside the CRM, no Studio, no cost)", "selectable": True, "reason": None}]
    for name, slot in (await _slots(session)).items():
        if slot.enabled:
            out.append({"value": name, "label": label_of(name), "selectable": slot.ready, "reason": None if slot.ready else "Slot not set up"})
    return out


async def check_names(session: AsyncSession, names: list[str], keep: set[str] | None = None) -> None:
    """A step's agent must be the stub or a marketing.agent.* slot that exists (a name already stored on the template is left alone, so an older template still saves)."""
    known = set(await _slots(session))
    bad = [n for n in names if n and n != STUB and n not in known and n not in (keep or set())]
    if bad:
        raise Unprocessable("These agents are not set up as Studio slots: " + ", ".join(bad) + ". Pick an agent from the list.")


async def check_template(session: AsyncSession, template: Any, stored: Any | None) -> None:
    """check_names for a template about to be saved: every step's agent must be the stub or an existing slot; names already on the stored template are left alone."""
    keep = {st.studio_agent for st in (stored.steps if stored else []) if st.studio_agent}
    await check_names(session, [st.studio_agent for st in template.steps if st.studio_agent], keep)


async def _stored(session: AsyncSession) -> dict[str, Any]:
    from gtm.modules.sourcing.settings import load as load_settings  # noqa: PLC0415

    value = ((await load_settings(session)).event_sweeps or {}).get(KEY)
    return value if isinstance(value, dict) else {}


async def defaults(session: AsyncSession) -> dict[str, dict[str, str | None]]:
    """The agents per channel: the seed with each saved entry over it."""
    saved = await _stored(session)
    return {name: {**SEED.get(name, dict.fromkeys(ROLES)), **{r: v for r, v in (saved.get(name) or {}).items() if r in ROLES}} for name in {*SEED, *saved}}


async def plan_for(session: AsyncSession, channel_name: str | None) -> Plan | None:
    """The live agents of a channel, or None when it has none (not in the setting)."""
    table = await defaults(session)
    entry = table.get(channel_name or "")
    if entry is None:  # the real name on the plan ("Comparison pages (5 new)", "LinkedIn founder and leader posts", "Pillar Pages") resolves to its registry channel, which is how the table is keyed
        from gtm.modules.marketing_plan import channel_types  # noqa: PLC0415

        registry = channel_types.entry_of(channel_name)
        entry = table.get(registry.name) if registry is not None else None
    if not entry or not any(entry.get(r) for r in ROLES):
        return None
    return Plan(research=entry.get("research"), draft=entry.get("draft"), checker=entry.get("checker"), package=entry.get("package"))


async def _write(session: AsyncSession, value: dict | None) -> None:
    from gtm.modules.sourcing.settings import load as load_settings  # noqa: PLC0415

    row = await load_settings(session)
    settings = {k: v for k, v in (row.event_sweeps or {}).items() if k != KEY}
    row.event_sweeps = {**settings, **({KEY: value} if value else {})}
    flag_modified(row, "event_sweeps")
    await session.flush()


async def save_defaults(session: AsyncSession, channel_name: str, roles: dict[str, str | None]) -> None:
    """Set one channel's agents (admin). Every named agent must be an enabled marketing.agent.* slot; otherwise 422 in plain words and nothing is saved."""
    from gtm.modules.marketing_plan import channel_types  # noqa: PLC0415

    entry = channel_types.entry_of(channel_name)
    if entry is None or not channel_types.BY_KEY[entry.type].editable or entry.type == "project":
        raise Unprocessable("That channel has no agent steps, so there are no default agents to set.")
    bad_role = [r for r in roles if r not in ROLES]
    if bad_role:
        raise Unprocessable("Unknown step: " + ", ".join(bad_role) + ".")
    slots = await _slots(session)
    off = [n for n in roles.values() if n and (n not in slots or not slots[n].enabled)]
    if off:
        raise Unprocessable("These agents are not enabled Studio slots: " + ", ".join(off) + ". Nothing was saved.")
    saved = await _stored(session)
    await _write(session, {**saved, entry.name: {r: roles.get(r) for r in ROLES}})


async def reset_defaults(session: AsyncSession, channel_name: str | None = None) -> None:
    """Back to the seed: one channel, or all of them."""
    saved = await _stored(session)
    if channel_name is None:
        await _write(session, None)
        return
    await _write(session, {k: v for k, v in saved.items() if k != channel_name} or None)


def _is_research(step: Any) -> bool:
    label = (step.label or "").lower()
    return getattr(step, "agent_action", None) in ("research", "gap") or label.startswith(("research", "find threads", "gap"))


def go_live(steps: list[Any], plan: Plan) -> list[Any]:
    """The steps with the plan's agents filled in: the agent steps (research / draft), the checker on the review step, the packager on the publish step. Other steps are untouched."""
    out = []
    for step in steps:
        update: dict[str, Any] = {}
        if step.kind == "agent" and getattr(step, "agent_action", None) not in ("none", "audit"):  # an automatic step (track results, the audit's own run) names no Studio agent
            name = plan.research if _is_research(step) else plan.draft
            if name:
                update = {"studio_agent": name}
        elif step.kind == "review" and plan.checker:
            update = {"agent_action": "checker", "studio_agent": plan.checker}
        elif step.kind == "publish" and plan.package:
            update = {"agent_action": "package", "studio_agent": plan.package}
        out.append(step.model_copy(update=update) if update else step)
    return out


def go_test(steps: list[Any]) -> list[Any]:
    """The steps back on the stub: every agent step uses it, and the checker / packager agents are cleared (nothing but the stub runs in test)."""
    out = []
    for step in steps:
        if step.kind == "agent" and getattr(step, "agent_action", None) in ("none", "audit"):
            out.append(step)
        elif step.kind == "agent":
            out.append(step.model_copy(update={"studio_agent": STUB}))
        elif step.studio_agent or step.agent_action in ("checker", "package"):
            out.append(step.model_copy(update={"studio_agent": None, "agent_action": None}))
        else:
            out.append(step)
    return out


async def live_refusal(session: AsyncSession, plan: Plan | None, motion: str | None = None) -> str | None:
    """Why this channel cannot go Live, in plain words; None when it can. The template's Motion must name a sales motion (M1 to M5), every agent it would use needs an enabled, ready slot, and the daily spend cap must be above 0."""
    from gtm.modules.content_sequences import agent_spend  # noqa: PLC0415 - agent_spend pulls in the run machinery

    if plan is None:
        return "No live agents are set for this kind of channel yet, so it stays on the test agent."
    if not has_sales_motion(motion):
        return "Choose the channel's sales motion (M1 to M5) under People and approval first: the Brief agent needs it. Nothing was changed."
    ready = {o["value"]: o for o in await options(session)}
    missing = [n for n in names_of(plan) if n not in ready or not ready[n]["selectable"]]
    if missing:
        return "These agents are not set up and enabled in Studio yet: " + ", ".join(missing) + ". Nothing was changed."
    cap, _, _ = await agent_spend.read(session)
    if not cap or cap <= 0:
        return "The daily agent spend cap is 0, so no live agent can run. An admin sets the cap on Channel types first. Nothing was changed."
    return None
