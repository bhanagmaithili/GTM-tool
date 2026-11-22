"""Binding table over the 14 production channel templates (read-only export, 22 Nov): for every channel and stage the agent the code picks is the agent named on that stage's OWN step, the stub only where the draft agent is the stub
(or that step names it), and a refusal where nothing is named. Also after Live fills the channel's agents and after Test puts them back on the stub. The expectation is written here independently of agent_binding's own reader."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gtm.modules.content_sequences import agent_binding
from gtm.modules.marketing_plan import agent_defaults, channel_template
from gtm.modules.marketing_plan.channel_template import ChannelTemplate, TemplateStep

DATA = json.loads((Path(__file__).parent / "fixtures" / "MKT-TEMPLATES-14-22NOV.json").read_text())["channels"]
NAMES = {"stub (test)", *(n for plan in agent_defaults.SEED.values() for n in plan.values() if n)}


def _template(channel: dict) -> ChannelTemplate:
    return ChannelTemplate(steps=[TemplateStep(**{k: s.get(k) for k in ("kind", "label", "studio_agent", "agent_action", "enabled") if s.get(k) is not None}) for s in channel["steps"]])


def _own(template: ChannelTemplate, stage: str) -> str:
    """The name written on the stage's own step, read plainly (independent of agent_binding): checker/package by their agent_action; of the agent steps with no agent_action, the LAST is the draft and the earlier ones the research (labels are never read)."""
    agent_steps = [s for s in template.steps if s.kind == "agent"]
    plain = [s for s in agent_steps if not s.agent_action]
    drafted = any(s.agent_action == "draft" for s in agent_steps)

    def role(s) -> str | None:
        if s.agent_action:
            return {"checker": "recheck"}.get(s.agent_action, s.agent_action)
        return "draft" if (s is plain[-1] and not drafted) else "research" if s.kind == "agent" else None

    for s in template.steps:
        if s.enabled and (s.studio_agent or "").strip().lower() not in ("", "none") and role(s) == stage and (s.kind == "agent" or stage in ("recheck", "package")):
            return s.studio_agent.strip()
    return ""


def _expected(template: ChannelTemplate, stage: str) -> str:
    own = _own(template, stage)
    return own or ("stub (test)" if stage != "draft" and _own(template, "draft") == "stub (test)" else "")


def _variants(channel: dict):
    base = _template(channel)
    yield "as saved", base
    plan = agent_defaults.Plan(**{r: agent_defaults.SEED.get(channel["channel"], {}).get(r) for r in agent_defaults.ROLES}) if channel["channel"] in agent_defaults.SEED else None
    if plan:
        yield "live", base.model_copy(update={"steps": agent_defaults.go_live(list(base.steps), plan)})
    yield "test", base.model_copy(update={"steps": agent_defaults.go_test(list(base.steps))})


def test_the_export_holds_the_14_production_channels():
    assert len(DATA) == 14


@pytest.mark.parametrize("channel", DATA, ids=lambda c: c["channel"])
def test_every_stage_binds_to_its_own_step(channel):
    for variant, template in _variants(channel):
        for stage in agent_binding.STAGES:
            got = agent_binding.stage_name(template, stage)
            assert got == _expected(template, stage), (channel["channel"], variant, stage)
            assert got in ("", *NAMES, *{s.studio_agent for s in template.steps if s.studio_agent})
        for row in agent_binding.preflight(template):  # the preflight shows exactly what the binding picks
            assert row["agent"] == (agent_binding.stage_name(template, row["stage"]) or None)
            assert row["kind"] == ("none" if not row["agent"] else "stub" if row["agent"] == "stub (test)" else "real")


def test_the_esk_shape_is_a_real_draft_agent_with_the_stub_research():
    esk = ChannelTemplate(steps=[TemplateStep(kind="agent", label="Research", studio_agent="stub (test)"), TemplateStep(kind="agent", label="Draft", agent_action="draft", studio_agent="social-drafter"),
                                 TemplateStep(kind="review", label="Author review", agent_action="checker", studio_agent="checker-short-formats"), TemplateStep(kind="publish", label="Publish", agent_action="package", studio_agent="internal-chat-packager")])
    assert [(r["stage"], r["agent"], r["kind"]) for r in agent_binding.preflight(esk)] == [("research", "stub (test)", "stub"), ("draft", "social-drafter", "real"), ("recheck", "checker-short-formats", "real"), ("package", "internal-chat-packager", "real")]
    assert channel_template  # keeps the import honest for the registry-driven names above


@pytest.mark.parametrize("name", ["Community answers", "Reddit and communities"])
def test_find_threads_is_research_and_draft_is_the_draft(name):
    channel = next(c for c in DATA if c["channel"] == name)
    assert [s["label"] for s in channel["steps"] if s["kind"] == "agent" and not s["agent_action"]] == ["Find threads", "Draft"]  # Data's export: no agent_action on either, so the position decides
    template = _template(channel)
    real_draft = template.model_copy(update={"steps": [st.model_copy(update={"studio_agent": "community-answer"}) if st.label == "Draft" else st for st in template.steps]})
    assert agent_binding.stage_name(real_draft, "research") == "stub (test)" and agent_binding.stage_name(real_draft, "draft") == "community-answer"  # a stub on Find threads never makes the draft stub
    assert {r["stage"]: r["agent"] for r in agent_binding.preflight(real_draft)} == {"research": "stub (test)", "draft": "community-answer", "package": None}
    real_find = template.model_copy(update={"steps": [st.model_copy(update={"studio_agent": "research"}) if st.label == "Find threads" else st for st in template.steps]})
    assert agent_binding.stage_name(real_find, "research") == "research" and agent_binding.stage_name(real_find, "draft") == "stub (test)"
