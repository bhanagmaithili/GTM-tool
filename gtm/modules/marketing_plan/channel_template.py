"""The channel template (Phase 1, slice 1): what a content sequence stores today, kept on a NEW-FLOW channel in its existing ``mp_channel.setup`` JSON under ``setup["template"]``. No migration.

One typed shape, ``ChannelTemplate``, is the contract: the setup page writes it, and the reader side (a sequence made from a channel) reads it with ``template_of``. It holds the owner, the approvers, the persona,
the motion text, the piece kind, the rhythm, the theme request wording and the workflow STEPS (kind, label, person, offset_days, approver, and a Studio agent on an agent step). It lives beside the older
``sections`` and ``steps`` keys of the setup and never touches them, so what is already saved for the 52 channels is unchanged. Nothing here sends, posts, schedules or starts a run.

Defaults per channel type come from the registry's default steps (``defaults_for``). The Studio agent is a free choice from ``STUDIO_AGENTS``; empty means the existing agent of the sequence
(the Marketing Content Pipeline, or the sequence agent). ``STUDIO_AGENTS`` is empty today: the new sample agents are added to it later.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from gtm.modules.content.schemas import Kind as PieceKind
from gtm.modules.marketing_plan import channel_types, setup_spec
from gtm.platform.schemas import PersonRef

TemplateStepKind = Literal["theme_request", "agent", "review", "approve", "publish"]
Rhythm = Literal["weekly", "monthly", "custom", "once"]
KEY = "template"
MAX_STEPS = 20
NO_AGENT_TYPES = ("project",)  # types whose steps are all done by people: no agent step, Studio agent or agent action
MAX_APPROVERS = 2  # the first approves, the second (optional) approves after the first

STEP_KIND_OPTIONS: tuple[tuple[str, str], ...] = (("theme_request", "Ask for the theme"), ("agent", "Agent step"), ("review", "Review"), ("approve", "Approve"), ("publish", "Publish"))
RHYTHM_OPTIONS: tuple[tuple[str, str], ...] = (("weekly", "Every week"), ("monthly", "Every month"), ("custom", "Every N days"), ("once", "One time only"))
PIECE_KIND_OPTIONS: tuple[tuple[str, str], ...] = (
    ("post", "Social post"), ("article", "Article"), ("page", "Page"), ("comparison_page", "Comparison page"), ("case_study", "Case study"), ("newsletter", "Newsletter issue"),
    ("founder_post", "Founder post"), ("video", "Video"), ("other", "Other"),
)
def _in(options: tuple[tuple[str, str], ...], value: str | None, what: str) -> str | None:
    if value in (None, ""):
        return None
    if value not in {v for v, _ in options}:
        raise ValueError(f"Pick one of the choices on the list for {what}.")
    return value


# The five sales motions, with the labels the content sequences use (content_sequences/pipeline.py SALES_MOTIONS). The stored value is the token with its label ("M3 SI Partner Suite"), so the Brief agent finds the M token.
SALES_MOTION_OPTIONS: tuple[tuple[str, str], ...] = (("M1 Enterprise", "M1 Enterprise"), ("M2 Mid-market/SMB", "M2 Mid-market/SMB"), ("M3 SI Partner Suite", "M3 SI Partner Suite"), ("M4 Outcome-priced support", "M4 Outcome-priced support"),
                                                     ("M5 Agent Studio via SIs", "M5 Agent Studio via SIs"))
_MOTION_TOKEN = re.compile(r"(?<![A-Za-z0-9])M([1-5])(?![A-Za-z0-9])", re.IGNORECASE)


def sales_motion_of(text: str | None) -> str | None:
    """M1 to M5 from a motion text (the same reading the Brief agent's inputs use), None when the text names no sales motion (for example a marketing motion such as "Be there")."""
    found = _MOTION_TOKEN.search(text or "")
    return f"M{found.group(1)}" if found else None


DEFAULT_MOTION = "M1 Enterprise"  # Reqs' default for a saved motion that names no sales motion; it is shown and used, and the stored text is only rewritten by the next Save


def effective_motion(text: str | None) -> str | None:
    """The motion that counts: the text itself when it names a sales motion (M1 to M5), else the default M1 for a non-empty text that does not (for example "Be there"); None for an empty one (a person chooses)."""
    said = (text or "").strip()
    if not said:
        return None
    return said if sales_motion_of(said) else DEFAULT_MOTION


STUDIO_AGENTS: tuple[tuple[str, str], ...] = (("stub (test)", "Stub agent (test only: answers inside the CRM, no Studio, no cost)"),)  # (value, label) of the Studio agents a step may use; the sample agents join later. Empty on a step = the existing agent.


class TemplateStep(BaseModel):
    kind: TemplateStepKind
    label: str | None = Field(None, max_length=200)
    person_id: uuid.UUID | None = Field(None, description="Who does the step; the channel's owner when left out.")
    offset_days: int = Field(0, ge=0, le=365, description="Days after the period starts.")
    approver_id: uuid.UUID | None = Field(None, description="An approve step only: who approves; the template's first approver when left out.")
    studio_agent: str | None = Field(None, max_length=80, description="An agent step only: one of the Studio agents the options list. Empty: the existing pipeline / sequence agent.")
    # The rest of the spec's step fields (spec 5). All optional with defaults, so a template saved before they existed stays valid; the runtime may carry them later.
    enabled: bool = Field(True, description="Use this step. A switched-off step stays in the list and is skipped.")
    who: str | None = Field(None, description="agent | agent_person | person | outside: who does it.")
    agent_action: str | None = Field(None, description="What the agent does: research | gap | draft | checker | package | audit | live | none.")
    starts: str | None = Field(None, description="slot | previous | fixed: when the step starts.")
    due: str | None = Field(None, description="Business days before the publish date: 10, 7, 5, 3, 2, 1 or 0 (the publish date).")
    send_back_to: int | None = Field(None, ge=1, le=20, description="An approve step only: the position (from 1) of the earlier step that work is sent back to.")
    rounds: str | None = Field(None, description="An approve step only: unlimited | 2 | 3. After the last round it escalates to Rakesh.")
    resubmitted: str | None = Field(None, description="An approve step only: back (straight back to who sent it back) | through (through every later step again).")
    comment_required: bool | None = Field(None, description="An approve step only: a comment is required when sending back.")
    tell_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10, description="People told when the step is done.")
    start_days: int | None = Field(None, ge=0, le=30, description="Starts 'fixed' only: how many business days before the publish date the step starts.")

    @model_validator(mode="after")
    def _only_where_it_applies(self) -> TemplateStep:
        if self.approver_id is not None and self.kind != "approve":
            raise ValueError("An approver belongs to an approve step only.")
        if self.studio_agent and self.kind != "agent" and self.agent_action not in ("checker", "package"):
            raise ValueError("A Studio agent belongs to an agent step, or to the checker on a review step and the packager on a publish step.")
        # Which agent names exist is the CRM's own list of Studio slots (checked when the template is saved, workflows.save_template), not a list in code.
        _in(setup_spec.STEP_WHO, self.who, "who does it")
        _in(setup_spec.STEP_AGENT, self.agent_action, "what the agent does")
        _in(setup_spec.STEP_STARTS, self.starts, "starts")
        _in(setup_spec.STEP_DUE, self.due, "due")
        _in(setup_spec.STEP_ROUNDS, self.rounds, "rounds allowed")
        _in(setup_spec.STEP_RESUBMIT, self.resubmitted, "when resubmitted")
        if self.kind != "approve" and (self.send_back_to is not None or self.rounds or self.resubmitted or self.comment_required is not None):
            raise ValueError("Only an approve step can send the work back, so send-back, rounds, resubmit and comment belong to approve steps.")
        if len(set(self.tell_ids)) != len(self.tell_ids):
            raise ValueError("Tell each person once.")
        if self.start_days is not None and self.starts != "fixed":
            raise ValueError("Days before the publish date belong to a step that starts on a fixed day.")
        return self


class ChannelTemplate(BaseModel):
    """What a sequence made from this channel starts with. Every part is optional: an empty part falls back to the channel's own owner and approver, or to the type's defaults."""

    owner_id: uuid.UUID | None = Field(None, description="Who runs the channel's sequence; the channel's owner when left out.")
    approver_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_APPROVERS, description="The first approves, the second (optional) after; the channel's approver when empty.")
    persona: str | None = Field(None, max_length=300, description="Who the content is for, in words; goes to the Brief agent.")
    motion: str | None = Field(None, max_length=120, description="The motion letter and audience, for example 'B - SI partner leads'; goes to the Brief agent.")
    piece_kind: PieceKind = "post"
    rhythm: Rhythm = "weekly"
    interval_days: int | None = Field(None, ge=1, le=366, description="Rhythm 'custom' only: days between periods.")
    theme_request: str | None = Field(None, max_length=2000, description="What the first (theme) task asks the person for; the standard wording when empty.")
    steps: list[TemplateStep] = Field(default_factory=list, max_length=MAX_STEPS)
    internal_chat_space: str | None = Field(None, max_length=120, description="Internal chat space (name only): where the internal-chat packager's message is shared. NO default: a person types it. Required only when a step uses the internal-chat packager.")
    agent_mode: Literal["test", "live"] = Field("test", description="test: every agent step uses the stub inside the CRM; live: the agents for this kind of channel. Changed only by the admin switch (PUT .../template/agent-mode).")

    @field_validator("persona", "motion", "theme_request", "internal_chat_space")
    @classmethod
    def _trim(cls, v: str | None) -> str | None:
        return (v or "").strip() or None

    @model_validator(mode="after")
    def _consistent(self) -> ChannelTemplate:
        if self.rhythm == "custom" and not self.interval_days:
            raise ValueError("A custom rhythm needs the number of days between periods.")
        if self.rhythm != "custom" and self.interval_days is not None:
            raise ValueError("Days between periods is for the custom rhythm only.")
        if len(set(self.approver_ids)) != len(self.approver_ids):
            raise ValueError("The two approvers must be different people.")
        for n, step in enumerate(self.steps, 1):
            if step.send_back_to is not None and step.send_back_to >= n:
                raise ValueError(f"Step {n}: a send-back goes to an earlier step.")
        return self


class ChannelTemplateOption(BaseModel):
    value: str
    label: str


class AgentOption(BaseModel):
    value: str
    label: str
    selectable: bool = Field(description="The stub, or an agent whose Studio slot is set up, enabled and ready.")
    reason: str | None = Field(None, description="Why it cannot be picked ('Slot not set up').")


class AgentModeBody(BaseModel):
    mode: Literal["test", "live"]


class ChannelTemplateOptions(BaseModel):
    step_kinds: list[ChannelTemplateOption]
    rhythms: list[ChannelTemplateOption]
    piece_kinds: list[ChannelTemplateOption]
    motions: list[ChannelTemplateOption] = Field(default_factory=list, description="The five sales motions (M1 to M5) with their labels: the template's Motion is one of these.")
    agents: list[AgentOption] = Field(default_factory=list, description="Every agent a step may name, with whether its Studio slot is ready: the step's Studio agent list reads this.")
    studio_agents: list[ChannelTemplateOption] = Field(description="The Studio agents an agent step may use. Empty today; a step with none chosen uses the existing agent.")
    who: list[ChannelTemplateOption]
    agent_actions: list[ChannelTemplateOption]
    starts: list[ChannelTemplateOption]
    dues: list[ChannelTemplateOption]
    rounds: list[ChannelTemplateOption]
    resubmits: list[ChannelTemplateOption]


APPROVAL_KEY = "template_approval"
ApprovalStatus = Literal["not_approved", "approved"]


class TemplateApproval(BaseModel):
    """Sign-off of the channel's template (slice 4): stored in the setup JSON under ``template_approval``. Saving a changed template puts it back to not_approved. The server-side gate that reads it is built elsewhere."""

    status: ApprovalStatus = "not_approved"
    approved_by: PersonRef | None = None
    approved_at: datetime | None = None
    changed_since: bool = Field(False, description="True when the template was edited after it was approved (status is then not_approved).")


class TemplateApprovalBody(BaseModel):
    approved: bool


class AgentPreflightRow(BaseModel):
    stage: str
    label: str = Field(description="Research, Draft, Check or Package.")
    agent: str | None = Field(None, description="The agent that will run this stage; null when none is named (the run would be refused).")
    kind: Literal["real", "stub", "none", "by_hand"] = Field(description="real or stub: an agent will run it; none: a step names no agent that can run (the run would be refused); by_hand: the plan names no agent for this stage on purpose (done by a person).")


class ChannelTemplateView(BaseModel):
    channel_id: uuid.UUID
    channel_name: str
    new_flow: bool = Field(description="The template is read by the new flow only; a channel on the old flow keeps its Sequences page.")
    editable: bool = Field(description="False for a type whose module is not built (Phase 2/3).")
    saved: bool = Field(description="False until someone saves a template: the shown template is then the defaults.")
    motion_defaulted: bool = Field(False, description="True when the saved motion names no sales motion: the template shows the default M1 Enterprise, and the next Save stores it.")
    template: ChannelTemplate = Field(description="What is saved, or the defaults while nothing is saved.")
    defaults: ChannelTemplate = Field(description="The type's defaults: steps from the registry's default steps, weekly rhythm, post kind.")
    options: ChannelTemplateOptions
    allow_agent: bool = Field(True, description="False for a type whose steps are done by people only (a project): the page hides agent steps, the Studio agent and the agent action.")
    approval: TemplateApproval = Field(default_factory=TemplateApproval, description="Whether Raghav or the CEO has approved this channel setup.")
    agent_preflight: list[AgentPreflightRow] = Field(default_factory=list, description="Read only: per stage, the agent that will run it. In Test, what Live would run; in Live, what runs now. Made by the same code as the binding. Calls nothing.")
    step_notes: list[str] = Field(default_factory=list, description="Read only: a plain note for each agent step with no Agent action that would not run because an earlier step drafts first.")
    step_preflight: list[AgentPreflightRow] = Field(default_factory=list, description="Read only: per stage the SAVED steps have, the agent each would bind to (the template exactly as stored, never the Live plan): the line shown under Workflow steps after a save.")


def _opts(pairs: tuple[tuple[str, str], ...]) -> list[ChannelTemplateOption]:
    return [ChannelTemplateOption(value=v, label=label) for v, label in pairs]


def options() -> ChannelTemplateOptions:
    return ChannelTemplateOptions(step_kinds=_opts(STEP_KIND_OPTIONS), rhythms=_opts(RHYTHM_OPTIONS), piece_kinds=_opts(PIECE_KIND_OPTIONS), studio_agents=_opts(STUDIO_AGENTS), motions=_opts(SALES_MOTION_OPTIONS), who=_opts(setup_spec.STEP_WHO), agent_actions=_opts(setup_spec.STEP_AGENT), starts=_opts(setup_spec.STEP_STARTS), dues=_opts(setup_spec.STEP_DUE), rounds=_opts(setup_spec.STEP_ROUNDS), resubmits=_opts(setup_spec.STEP_RESUBMIT))


def kind_of_step(name: str) -> TemplateStepKind:
    """The template step kind a registry default step name stands for: 'Author review' is a review, 'Approval' an approve, 'Publish' a publish, a theme or brief step asks for the theme, the rest are agent steps."""
    n = name.lower()
    if "approv" in n:
        return "approve"
    if "review" in n:
        return "review"
    if "publish" in n or "post" in n:
        return "publish"
    if "topic" in n or "brief" in n or "theme" in n or "specify" in n:
        return "theme_request"
    if n in ("build", "test"):
        return "review"  # a project's build and test are done by a person
    if "launch" in n:
        return "publish"
    return "agent"


# The spec's step timing per type and step name: (starts, due). due is business days before the publish date, "0" = on the publish date. Steps not listed here have no timing set.
TIMING: dict[str, dict[str, tuple[str, str]]] = {
    "piece": {"Research": ("slot", "10"), "Topic and brief": ("previous", "7"), "Draft": ("previous", "5"), "Author review": ("previous", "3"), "Approval": ("previous", "2"), "Publish": ("previous", "0")},
    "community_answer": {"Find threads": ("slot", "3"), "Draft": ("previous", "2"), "Approval": ("previous", "1"), "Post by hand": ("previous", "0")},
}


# Phase 2 pilot: who does each step, what the agent does and which agent it names, per type and step name: (who, agent_action, studio_agent). "Track results" and "Re-check" are automatic (the monitor / the audit's own re-run), never a person's task;
# AI answers: Draft is the short-answer drafter (Studio's 'Mkt v2 AI Answer'), the check before author review is the short-format checker, and Publish is by hand (action "none": no packager).
ACTIONS: dict[str, dict[str, tuple[str | None, str, str | None]]] = {
    "ai_answers": {"Gap analysis": ("agent", "gap", None), "Draft": ("agent", "draft", "ai-answer"), "Author review": (None, "checker", "checker-short-formats"), "Publish": ("person", "none", None), "Track results": ("agent", "none", None)},
    "audit": {"Run the audit": ("agent", "audit", None), "Triage findings": ("person", "none", None), "Fix": ("person", "none", None), "Re-check": ("agent", "audit", None)},
}


def _acting(type_key: str | None, name: str) -> dict[str, Any]:
    who, action, agent = ACTIONS.get(type_key or "", {}).get(name, (None, "", None))
    return {k: v for k, v in {"who": who, "agent_action": action or None, "studio_agent": agent}.items() if v}


def defaults_for(type_key: str | None) -> ChannelTemplate:
    """A type's default template: its registry default steps as typed steps, spaced one day apart, weekly, post."""
    ctype = channel_types.BY_KEY.get(type_key or "")
    people_only = bool(ctype and ctype.key in NO_AGENT_TYPES)
    timing = TIMING.get(type_key or "", {})
    steps = [TemplateStep(kind=kind_of_step(name), label=name, offset_days=min(n, 365), **({"who": "person"} if people_only else {}), **({"starts": timing[name][0], "due": timing[name][1]} if name in timing else {}),
                          **_acting(type_key, name))
             for n, name in enumerate(ctype.steps if ctype else ())]
    return ChannelTemplate(steps=steps, rhythm="once" if people_only else "weekly", **({"piece_kind": "article"} if type_key == "ai_answers" else {}))


def template_of(setup: dict[str, Any] | None) -> ChannelTemplate | None:
    """The saved template of a channel's setup JSON, or None when nothing is saved (or what is stored no longer fits the shape). The reader side calls this with ``channel.setup``."""
    raw = (setup or {}).get(KEY)
    if not raw:
        return None
    try:
        return ChannelTemplate.model_validate(raw)
    except ValidationError:
        return None


def stored(template: ChannelTemplate) -> dict[str, Any]:
    """The JSON that goes into ``setup["template"]``: the typed shape, ids as strings."""
    return template.model_dump(mode="json")


def approval_of(setup: dict[str, Any] | None, people: dict[uuid.UUID, str] | None = None) -> TemplateApproval:
    """The sign-off stored in the setup JSON (the reader side's call too); ``people`` maps user ids to names for the approved_by block."""
    raw = (setup or {}).get(APPROVAL_KEY) or {}
    by = uuid.UUID(raw["by"]) if raw.get("by") else None
    return TemplateApproval(status="approved" if raw.get("status") == "approved" else "not_approved", approved_by=PersonRef(id=by, name=(people or {}).get(by, "")) if by else None,
                            approved_at=datetime.fromisoformat(raw["at"]) if raw.get("at") else None, changed_since=bool(raw.get("changed_since")))


INTERNAL_CHAT_PACKAGER = "internal-chat-packager"


def ready_gaps(setup: dict[str, Any] | None, *, has_owner: bool, has_approver: bool, has_output_goal: bool, who_for: bool = True) -> list[str]:
    """What is still missing for the channel template to count as complete (Phase 1 definition of done): an owner, an approver, a persona, a motion, at least one step in use, and an output goal.
    The channel's own owner and approver count; so do the template's. Empty means "Configured today"."""
    template = template_of(setup)
    gaps = []
    if not (has_owner or (template and template.owner_id)):
        gaps.append("owner")
    if not (has_approver or (template and template.approver_ids)):
        gaps.append("approver")
    if who_for and not (template and template.persona):
        gaps.append("persona")  # an audit has no persona (who it is for) and its motion is fixed by its category: who_for is False for it
    if who_for and not (template and effective_motion(template.motion)):
        gaps.append("motion")  # empty only: a text with no sales motion counts as the default M1 (effective_motion)
    if not (template and any(step.enabled for step in template.steps)):
        gaps.append("at least one step")
    if not has_output_goal:
        gaps.append("output goal")
    if template and not template.internal_chat_space and any(step.enabled and step.studio_agent == INTERNAL_CHAT_PACKAGER for step in template.steps):
        gaps.append("internal chat space")  # only a channel whose packaging step is the internal-chat packager
    return gaps
