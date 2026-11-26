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
PICK = "Pick the agent for this step first."
SLOT_PREFIX = "marketing.agent."
STUB_SLOT = f"{SLOT_PREFIX}stub"
STUB = "stub (test)"


@dataclass(frozen=True)
class Binding:
    name: str
    slot_key: str | None  # None for the stub: it needs no Studio slot
    setup: dict[str, Any] = field(default_factory=dict)  # the channel's setup, for the stub's test-only mode
    extra: dict[str, Any] = field(default_factory=dict)  # added to the Studio run's request
    refusal: str | None = None  # set when a channel-keyed run has no usable agent: the run must not start at all

    @property
    def stub(self) -> bool:
        return self.name == STUB


ACTION_OF = {"draft": "draft", "redraft": "draft", "research": "research", "recheck": "checker", "package": "package"}  # the stage a run is in -> the template step's agent action that names its agent


def _drafters_by_name(steps: list, plain: list[int]) -> dict[int, str] | None:  # noqa: ANN001
    """Two or more agent steps with no action that all NAME a drafter (a Blog template that has a long-form Draft and a social Social Sharing step, Rakesh 26 Nov 2026): the last-one-drafts rule gave the draft
    to the social drafter and a 150-word social post came back as the blog. Read by the agent's own name instead: a research agent researches, the FIRST drafter drafts, and a later drafter has no stage of its own
    ("none"). None whenever it does not apply, so every other template reads exactly as before by position: fewer than two drafters, a step with no agent named, or any stub (the all-stub channel)."""
    names = {i: (getattr(steps[i], "studio_agent", None) or "").strip().lower() for i in plain}
    if len(plain) < 2 or not all(names.values()) or any(n.startswith("stub") for n in names.values()):
        return None
    from gtm.modules.marketing_plan import step_binding  # noqa: PLC0415 - lazy: that package imports this one

    if any(step_binding.family(n) for n in names.values()):
        return None  # a checker or packager with no action is the wrong-kind trap (refused at save by step_binding.wrong_kind), never a second drafter
    drafters = [i for i in plain if not names[i].startswith("research")]
    if len(drafters) < 2:
        return None
    return {**{i: "research" for i in plain if i not in drafters}, drafters[0]: "draft", **{i: "none" for i in drafters[1:]}}


def actions_of(steps) -> list[str | None]:  # noqa: ANN001
    """What each step's agent does: a step's own agent_action wins. Agent steps with none: when the template says which one drafts, the others research; when several of them name a drafter, the first drafter drafts and the
    later ones have no stage (see _drafters_by_name); otherwise, by POSITION and never by label, the LAST is the draft and any earlier one is research or find-threads. Steps that are not agent steps have none.
    (Switched-off steps still count for position.)"""
    steps = list(steps)
    plain = [i for i, s in enumerate(steps) if s.kind == "agent" and not getattr(s, "agent_action", None)]
    drafted = any(s.kind == "agent" and getattr(s, "agent_action", None) == "draft" and getattr(s, "enabled", True) for s in steps)
    out: list[str | None] = [getattr(s, "agent_action", None) or None for s in steps]
    named = None if drafted else _drafters_by_name(steps, plain)
    for i in plain:
        out[i] = named[i] if named else "draft" if (i == plain[-1] and not drafted) else "research"
    return out


def _agent_in(template, label: str | None, action: str) -> str:  # noqa: ANN001
    steps = list(template.steps) if template else []
    named = [s for s, act in zip(steps, actions_of(steps), strict=True) if getattr(s, "enabled", True) and act == action and (action in ("checker", "package") or s.kind == "agent") and (s.studio_agent or "").strip().lower() not in ("", "none")]
    pick = next((s for s in named if label and s.label == label), named[0] if named else None)
    return (pick.studio_agent or "").strip() if pick else ""


def _template_agent(setup: dict | None, label: str | None = None, action: str = "draft") -> str:
    """The Studio agent the channel template names for one stage role ('' when none). CP1's shape: the draft agent and the research agent are the studio_agent of an AGENT step (agent_action draft, or research); the checker is the studio_agent of
    the review step whose agent_action is "checker" and the packager of the publish step whose agent_action is "package" (any step kind). A step switched off is skipped; with several, the one with the run's step label, else the first named."""
    return _agent_in(channel_template.template_of(setup), label, action)


def stage_name(template, stage: str, label: str | None = None) -> str:  # noqa: ANN001
    """THE ONE RULE for which agent runs a stage ('' = refusal): the name on the stage's own step; else the stub for a stage whose step names none while the DRAFT agent is the stub (the all-stub channel runs locally at no cost);
    a real draft agent is never reused for another stage. resolve and for_stage use it, and so does the read-only preflight (preflight below): one code path, no second implementation."""
    name = _agent_in(template, label, ACTION_OF[stage])
    return name or (STUB if stage != "draft" and _agent_in(template, None, "draft") == STUB else "")


STAGES = ("research", "draft", "recheck", "package")
STAGE_LABEL = {"research": "Research", "draft": "Draft", "recheck": "Check", "package": "Package"}


def preflight(template) -> list[dict[str, str | None]]:  # noqa: ANN001
    """What each stage the template has would run, read only: {stage, label, agent, kind} with kind real | stub | none (none = the run would be refused). Calls nothing and writes nothing."""
    steps = list(template.steps) if template else []
    acts = actions_of(steps)

    def has(stage: str) -> bool:
        return any(getattr(s, "enabled", True) and (a == ACTION_OF[stage] or (stage == "recheck" and s.kind == "review") or (stage == "package" and s.kind == "publish" and a != "none")) for s, a in zip(steps, acts, strict=True))

    rows = []
    for stage in STAGES:
        if has(stage):
            name = stage_name(template, stage)
            rows.append({"stage": stage, "label": STAGE_LABEL[stage], "agent": name or None, "kind": "none" if not name else "stub" if name == STUB else "real"})
    return rows


async def _setup_of(session: AsyncSession, seq: Sequence) -> dict | None:
    channel = await target.of_channel(session, seq.program, seq.channel)
    return channel.setup if channel is not None else None


async def resolve(session: AsyncSession, seq: Sequence, run: Run) -> Binding | None:
    """The bound agent, or None for today's agent (a channel whose new flow is OFF only).
    HARD GUARD: EVERY run of a new-flow channel, whether or not an old approved sequence exists, uses only the agent named on the channel template's draft step. With none named (or "none") it gets a refusal and never starts;
    it never reads or uses the old sequence's pipeline / sequence_run choice, which is a paid draft."""
    if not await run_steps.new_flow_on(session, seq):
        return None
    refuse = Binding(name="", slot_key=None, refusal=PICK)
    run_steps_ = list((await run_template.of_run(session, run)).steps)
    step = next((s for s, a in zip(run_steps_, actions_of(run_steps_), strict=True) if s.kind == "agent" and a == "draft"), None)  # the DRAFT step, never the first agent step (a Research step set to stub must not decide the draft)
    if step is None:
        return refuse
    setup = await _setup_of(session, seq)
    name = stage_name(channel_template.template_of(setup), "draft", step.label)
    if not name:
        return refuse
    return Binding(name=name, slot_key=None if name == STUB else f"{SLOT_PREFIX}{name}", setup=setup or {}, extra={"studio_agent": name, "contract_version": CONTRACT_VERSION})


async def for_stage(session: AsyncSession, seq: Sequence, run: Run, stage: str) -> Binding | None:
    """The agent for a LATER stage of a new-flow run (redraft, recheck, package): the one the channel template names on the step with that agent action (draft, checker, package). Same hard guard: none named is a refusal,
    never today's paid agent. None = a channel whose flow is off: today's path. The stub is allowed (its callers say what it can do)."""
    if not await run_steps.new_flow_on(session, seq):
        return None
    setup = await _setup_of(session, seq)
    name = stage_name(channel_template.template_of(setup), stage)  # a name on the stage's own step wins; the stub only where the draft agent is the stub; never a real draft agent reused
    if not name:
        return Binding(name="", slot_key=None, refusal=PICK)
    return Binding(name=name, slot_key=None if name == STUB else f"{SLOT_PREFIX}{name}", setup=setup or {}, extra={"studio_agent": name, "contract_version": CONTRACT_VERSION})


async def _reason(session: AsyncSession, agent_name: str, bound: Binding | None) -> str | None:
    from gtm.modules.content_sequences import agent  # lazy: agent imports this module

    if bound is None:
        return await agent.unavailable(session, agent_name)
    if bound.refusal:
        return bound.refusal
    if bound.stub:
        return None  # the in-CRM stub never reaches Studio and costs nothing: no switch is needed for it
    if not await agent.switch_on(session):
        return "Agent drafting is switched off, so this Draft step is for a person to write."
    slot = await session.get(StudioJobSlotRecord, bound.slot_key or "")
    return None if slot is not None and slot.ready else f"The Studio agent '{bound.name}' chosen on this channel isn't set up yet, so this Draft step is for a person to write."


async def why_not(session: AsyncSession, agent_name: str, bound: Binding | None, run: Run) -> str | None:
    """Why the agent can't start now, in plain words; None when it can. Today's agent: agent.unavailable, as before. A bound agent: the refusal, the same switch, then its own slot (the stub needs none).
    On a new-flow run the reason is also left on the run as its waiting reason; nothing else is made and no Studio call happens."""
    why = await _reason(session, agent_name, bound)
    if why and bound is not None and run.agent_state in (None, "waiting", "failed"):
        run.agent_state, run.agent_message = "waiting", why
    return why


async def slot_of(session: AsyncSession, bound: Binding | None, default_key: str) -> Any:
    """The slot the run is queued on: the bound agent's own, a stand-in for the stub (it never reaches Studio), else today's."""
    if bound is None:
        return await session.get(StudioJobSlotRecord, default_key)
    return SimpleNamespace(key=f"{SLOT_PREFIX}stub", studio_id=None) if bound.stub else await session.get(StudioJobSlotRecord, bound.slot_key or "")


async def settle(session: AsyncSession, seq: Sequence, run: Run, studio: Any, bound: Binding | None, now: datetime) -> None:
    """The stub answers at once, inside the CRM; any other bound agent waits for Studio as usual."""
    if bound is not None and bound.stub:
        await agent_stub.settle(session, studio, run, seq, bound.setup, now)
