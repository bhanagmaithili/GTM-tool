"""S3: which Studio agent drafts a step on a NEW-FLOW channel.

A channel with the new flow ON names a Studio agent on its agent step (``TemplateStep.studio_agent`` in the channel template, marketing_plan/channel_template.py, kept in ``setup["template"]``). When it is set,
the draft goes to that agent instead of the sequence's ``pipeline`` / ``sequence_run`` choice; empty, and every channel with the flow OFF, keeps today's agent untouched. The run's own steps (run_template.of_run)
say whether it has an agent step at all (one switched off for the run never starts an agent). A named agent is the Studio job slot ``marketing.agent.<name>`` (new rows need no code); the STUB agent
(``STUB``, "stub (test)") is not a slot: it answers inside the CRM (agent_stub), so it needs no Studio and costs nothing. The request carries ``contract_version`` ("1.0") and the agent's name.
Nothing here posts or sends. A named agent whose slot isn't there or isn't ready is said in plain words and the step stays for a person (never another agent's paid run).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_stub, run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_plan import channel_template, target
from gtm.modules.sourcing.models import StudioJobSlotRecord

CONTRACT_VERSION = agent_stub.CONTRACT_VERSION
SLOT_PREFIX = "marketing.agent."
STUB = "stub (test)"


@dataclass(frozen=True)
class Binding:
    name: str
    slot_key: str | None  # None for the stub: it needs no Studio slot
    setup: dict[str, Any] = field(default_factory=dict)  # the channel's setup, for the stub's test-only mode
    extra: dict[str, Any] = field(default_factory=dict)  # added to the Studio run's request

    @property
    def stub(self) -> bool:
        return self.name == STUB


def _template_agent(setup: dict | None, label: str | None = None) -> str:
    """The Studio agent named on the channel template's DRAFT agent step ('' when none); with several, the one with the run's step label, else the first named. A step switched off is skipped, and a step whose
    agent action is something other than draft (research, gap, checker, package, audit, live, none) is not the drafting agent, so it never takes the draft. The other step fields are ignored here."""
    template = channel_template.template_of(setup)
    named = [s for s in (template.steps if template else []) if s.kind == "agent" and getattr(s, "enabled", True) and (getattr(s, "agent_action", None) or "draft") == "draft" and (s.studio_agent or "").strip()]
    pick = next((s for s in named if label and s.label == label), named[0] if named else None)
    return (pick.studio_agent or "").strip() if pick else ""


async def _setup_of(session: AsyncSession, seq: Sequence) -> dict | None:
    channel = await target.of_channel(session, seq.program, seq.channel)
    return channel.setup if channel is not None else None


async def resolve(session: AsyncSession, seq: Sequence, run: Run) -> Binding | None:
    """The bound agent, or None for today's agent: the channel's new flow must be ON, the run must have an agent step, and the channel template's agent step must name an agent."""
    if not await run_steps.new_flow_on(session, seq):
        return None
    step = next((s for s in (await run_template.of_run(session, run)).steps if s.kind == "agent"), None)
    if step is None:
        return None
    setup = await _setup_of(session, seq)
    name = _template_agent(setup, step.label)
    if not name:
        return None
    return Binding(name=name, slot_key=None if name == STUB else f"{SLOT_PREFIX}{name}", setup=setup or {}, extra={"studio_agent": name, "contract_version": CONTRACT_VERSION})


async def why_not(session: AsyncSession, agent_name: str, bound: Binding | None) -> str | None:
    """Why the agent can't start now, in plain words; None when it can. Today's agent: agent.unavailable, as before. A bound agent: the same switch, then its own slot (the stub needs none)."""
    from gtm.modules.content_sequences import agent  # lazy: agent imports this module

    if bound is None:
        return await agent.unavailable(session, agent_name)
    if not await agent.switch_on(session):
        return "Agent drafting is switched off, so this Draft step is for a person to write."
    if bound.stub:
        return None
    slot = await session.get(StudioJobSlotRecord, bound.slot_key or "")
    return None if slot is not None and slot.ready else f"The Studio agent '{bound.name}' chosen on this channel isn't set up yet, so this Draft step is for a person to write."


async def slot_of(session: AsyncSession, bound: Binding | None, default_key: str) -> Any:
    """The slot the run is queued on: the bound agent's own, a stand-in for the stub (it never reaches Studio), else today's."""
    if bound is None:
        return await session.get(StudioJobSlotRecord, default_key)
    return SimpleNamespace(key=f"{SLOT_PREFIX}stub", studio_id=None) if bound.stub else await session.get(StudioJobSlotRecord, bound.slot_key or "")


async def settle(session: AsyncSession, seq: Sequence, run: Run, studio: Any, bound: Binding | None, now: datetime) -> None:
    """The stub answers at once, inside the CRM; any other bound agent waits for Studio as usual."""
    if bound is not None and bound.stub:
        await agent_stub.settle(session, studio, run, seq, bound.setup, now)
