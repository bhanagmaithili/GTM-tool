"""The agent of each stage is read from that stage's own template step: a Research step set to stub never decides the draft; no step for a stage = the guard refusal (never the first agent step)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from gtm.modules.content_sequences import agent_binding, run_steps, run_template
from gtm.modules.marketing_plan import channel_template


def _setup(research, draft, check="checker-short-formats", package="internal-chat-packager"):
    steps = [{"kind": "agent", "label": "Research", "studio_agent": research}, {"kind": "agent", "label": "Draft", "studio_agent": draft, "agent_action": "draft"},
             {"kind": "review", "label": "Review", "studio_agent": check, "agent_action": "checker"}, {"kind": "publish", "label": "Publish", "studio_agent": package, "agent_action": "package"}]
    return {"template": {"steps": steps}}


def _resolve(monkeypatch, setup, run_labels=("Research", "Draft")):
    async def on(session, seq):
        return True

    async def setup_of(session, seq):
        return setup

    async def of_run(session, run):
        return SimpleNamespace(steps=[SimpleNamespace(kind="agent", label=lab) for lab in run_labels])

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    monkeypatch.setattr(agent_binding, "_setup_of", setup_of)
    monkeypatch.setattr(run_template, "of_run", of_run)
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"), ("social-drafter", "D"), ("deep", "R")))
    return asyncio.run(agent_binding.resolve(None, None, None))


def test_a_stub_research_step_does_not_decide_the_draft(monkeypatch):
    b = _resolve(monkeypatch, _setup("stub (test)", "social-drafter"))
    assert b.name == "social-drafter" and b.refusal is None


def test_a_real_research_step_does_not_stop_a_stub_draft(monkeypatch):
    b = _resolve(monkeypatch, _setup("deep", "stub (test)"))
    assert b.stub


def test_no_draft_step_is_the_refusal(monkeypatch):
    assert _resolve(monkeypatch, {"template": {"steps": [{"kind": "agent", "label": "Research", "agent_action": "research", "studio_agent": "deep"}]}}, run_labels=("Research",)).refusal == agent_binding.PICK
    assert _resolve(monkeypatch, _setup("deep", None)).refusal == agent_binding.PICK


def test_each_stage_reads_its_own_step():
    s = _setup("stub (test)", "social-drafter")
    assert [agent_binding._template_agent(s, None, a) for a in ("research", "draft", "checker", "package")] == ["stub (test)", "social-drafter", "checker-short-formats", "internal-chat-packager"]


def _stage(monkeypatch, setup, stage):
    async def on(session, seq):
        return True

    async def setup_of(session, seq):
        return setup

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    monkeypatch.setattr(agent_binding, "_setup_of", setup_of)
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"), ("social-drafter", "D"), ("checker-short-formats", "C"), ("internal-chat-packager", "P")))
    return asyncio.run(agent_binding.for_stage(None, None, None, stage))


def test_the_exact_esk_shape_binds_every_stage_on_its_own_step(monkeypatch):
    s = _setup("stub (test)", "social-drafter")
    assert _resolve(monkeypatch, s).name == "social-drafter" and not _resolve(monkeypatch, s).stub  # draft = the real agent
    assert _stage(monkeypatch, s, "research").stub  # research = stub, and that never makes another stage stub
    assert _stage(monkeypatch, s, "recheck").name == "checker-short-formats"
    assert _stage(monkeypatch, s, "package").name == "internal-chat-packager"
    assert _stage(monkeypatch, s, "redraft").name == "social-drafter"


def test_the_all_stub_channel_still_packages_locally_and_a_real_channel_refuses_a_stage_with_no_agent(monkeypatch):
    assert _stage(monkeypatch, _setup("stub (test)", "stub (test)", check=None, package=None), "package").stub  # rev 734: all-stub packages in the CRM
    real = _stage(monkeypatch, _setup("stub (test)", "social-drafter", check=None, package=None), "package")
    assert real.refusal == agent_binding.PICK and not real.stub  # a real draft agent is never reused for another stage
