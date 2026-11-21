"""Agent mode (Phase 1): ONE admin switch per channel, Test (stub) or Live agents, and the agents each kind of channel uses when it is Live.

Live fills the channel template's agent steps from the table below (the research / find-threads step, the drafter, the checker on the review step, the packager on the publish step); Test puts them back on the stub that
answers inside the CRM at no cost. Switching to Live is refused, with the reason, unless every agent it would use has a ready Studio slot (``marketing.agent.<name>``) AND the new-flow spend cap is above 0. Nothing here
switches by itself, calls Studio, sends, posts or spends. A project has people-only steps and no switch.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

STUB = "stub (test)"
SLOT_PREFIX = "marketing.agent."
LABELS = {
    "research": "Research agent", "longform": "Long-form drafter", "checker": "Checker (long-form)", "framer-packager": "Framer packager", "social-drafter": "Social drafter", "checker-short-formats": "Checker (short formats)",
    "linkedin-packager": "LinkedIn packager", "internal-chat-packager": "Internal chat packager", "email-drafter": "Email drafter", "brevo-packager": "Brevo packager", "script-drafter": "Script drafter",
    "community-answer": "Community answer drafter",
}


@dataclass(frozen=True)
class Plan:
    research: str | None
    draft: str
    checker: str | None
    package: str | None


_LONG = Plan("research", "longform", "checker", "framer-packager")
_LINKEDIN = Plan(None, "social-drafter", "checker-short-formats", "linkedin-packager")
_COMMUNITY = Plan("research", "community-answer", "checker-short-formats", None)
_VIDEO = Plan(None, "script-drafter", "checker-short-formats", None)
BY_CHANNEL: dict[str, Plan] = {  # registry channel name -> its agents
    "Blog articles": _LONG, "Pillar pages": _LONG, "Comparison pages": _LONG, "Case studies": _LONG,
    "LinkedIn company page": _LINKEDIN, "Founder and leader posts": _LINKEDIN,
    "Employee share kit": Plan(None, "social-drafter", "checker-short-formats", "internal-chat-packager"),
    "Newsletter": Plan(None, "email-drafter", "checker-short-formats", "brevo-packager"),
    "YouTube": _VIDEO, "Prebuilt demo videos": _VIDEO,
    "Community answers": _COMMUNITY, "Reddit and communities": _COMMUNITY,
}
NAMES = frozenset(LABELS)


def names_of(plan: Plan) -> list[str]:
    return [n for n in (plan.research, plan.draft, plan.checker, plan.package) if n]


def _is_research(step: Any) -> bool:
    label = (step.label or "").lower()
    return getattr(step, "agent_action", None) in ("research", "gap") or label.startswith(("research", "find threads", "gap"))


def go_live(steps: list[Any], plan: Plan) -> list[Any]:
    """The steps with the plan's agents filled in: the agent steps (research / draft), the checker on the review step, the packager on the publish step. Other steps are untouched."""
    out = []
    for step in steps:
        update: dict[str, Any] = {}
        if step.kind == "agent":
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
        if step.kind == "agent":
            out.append(step.model_copy(update={"studio_agent": STUB}))
        elif step.studio_agent or step.agent_action in ("checker", "package"):
            out.append(step.model_copy(update={"studio_agent": None, "agent_action": None}))
        else:
            out.append(step)
    return out


async def options(session: AsyncSession) -> list[dict[str, Any]]:
    """Every agent a step may name: {value, label, selectable, reason}. The stub is always selectable; a Studio agent only when its slot is ready."""
    from gtm.modules.sourcing.models import StudioJobSlotRecord  # noqa: PLC0415 - kept out of module load

    out = [{"value": STUB, "label": "Stub agent (test only: answers inside the CRM, no Studio, no cost)", "selectable": True, "reason": None}]
    for name, label in LABELS.items():
        slot = await session.get(StudioJobSlotRecord, f"{SLOT_PREFIX}{name}")
        why = None if slot is not None and slot.ready else ("Slot not set up" if slot is None else "Switched off or not ready")
        out.append({"value": name, "label": label, "selectable": why is None, "reason": why})
    return out


async def live_refusal(session: AsyncSession, plan: Plan | None) -> str | None:
    """Why this channel cannot go Live, in plain words; None when it can. Every agent it would use needs a ready slot, and the daily spend cap must be above 0."""
    from gtm.modules.content_sequences import agent_spend  # noqa: PLC0415 - agent_spend pulls in the run machinery

    if plan is None:
        return "No live agents are set for this kind of channel yet, so it stays on the test agent."
    ready = {o["value"]: o for o in await options(session)}
    missing = [n for n in names_of(plan) if not ready[n]["selectable"]]
    if missing:
        return "These agents are not set up and enabled in Studio yet: " + ", ".join(missing) + ". Nothing was changed."
    cap, _, _ = await agent_spend.read(session)
    if not cap or cap <= 0:
        return "The daily agent spend cap is 0, so no live agent can run. An admin sets the cap on Channel types first. Nothing was changed."
    return None
