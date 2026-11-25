"""A template must not bind a stage to an agent of the wrong kind. The server reads an agent step with no Agent action BY POSITION (the last one drafts, an earlier one researches), so a 'Check' step added as kind agent with no action and the agent checker-short-formats silently became the DRAFT agent and every fresh slot failed with 'missing piece.body_md'. Saving such a template is refused, in plain words, naming the step and what to set. Valid templates bind exactly as before. Pure: reads the template only, calls nothing."""
from __future__ import annotations

from typing import Any

WHAT = {"draft": "draft the piece", "research": "do the research"}
SET_TO = {"checker": "Checker", "packager": "Package"}


def family(name: str | None) -> str | None:
    """'checker' for checker and the checker-* agents, 'packager' for the *-packager agents, else None (a drafter, a researcher, the stub)."""
    n = (name or "").strip().lower()
    if n == "checker" or n.startswith("checker-"):
        return "checker"
    if n.endswith("-packager") or n == "packager":
        return "packager"
    return None


def unclear(steps: list[Any]) -> list[str]:
    """One plain note per agent step that has no Agent action and would not run: another step with a drafting agent drafts first, so this one has no stage of its own. Not a refusal (the template still saves): the
    note says what to set, so the template says what it does instead of leaving it to the order of the steps."""
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415 - lazy: that package imports this one

    steps = list(steps)
    out = []
    for n, (step, act) in enumerate(zip(steps, agent_binding.actions_of(steps), strict=True), 1):
        if step.kind == "agent" and not getattr(step, "agent_action", None) and act == "none":
            out.append(f"Step {n} ({getattr(step, 'label', None) or step.kind}): the agent '{step.studio_agent}' drafts too, but an earlier step drafts first, so this one is not run by itself. Set its Agent action to say what it does.")
    return out


def wrong_kind(steps: list[Any]) -> list[str]:
    """One plain sentence per enabled step whose agent is the wrong kind for the stage it would run: a checker-family agent on a draft or research stage, or a packager on a draft or research stage."""
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415 - lazy: that package imports this one

    steps = list(steps)
    acts = agent_binding.actions_of(steps)
    out = []
    for n, (step, act) in enumerate(zip(steps, acts, strict=True), 1):
        kind = family(getattr(step, "studio_agent", None))
        if not getattr(step, "enabled", True) or kind is None or act not in WHAT:
            continue
        why = f"it has no Agent action, so the server reads it by position ({'the last agent step drafts' if act == 'draft' else 'an earlier agent step researches'})" if not getattr(step, "agent_action", None) else f"its Agent action is {act}"
        out.append(f"Step {n} ({getattr(step, 'label', None) or step.kind}): the agent '{step.studio_agent}' is a {kind} agent, but this step would {WHAT[act]} because {why}. Set its Agent action to {SET_TO[kind]}, or pick an agent that does the {act}.")
    return out
