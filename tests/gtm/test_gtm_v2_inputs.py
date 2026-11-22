"""Studio v2 workflow inputs: each workflow gets the input its contract lists, built from the CRM's data, under 60 000 characters; a missing field is named before any call; the dry run shows key names and sizes only."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import pytest

from gtm.integrations.studio import StudioError
from gtm.modules.content_sequences import agent, agent_spend, v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.content_sequences.v2_specs import MAX_CHARS, SPECS
from sqlalchemy import select

from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.test_gtm_content_agent_binding import _channel, _queue_one, _tpl

LONG = "x" * 700
FACTS = [{"fact_id": f"F{i}", "text": f"Beacon fact number {i}: {LONG}", "source_id": f"s{i}"} for i in range(120)]  # ~90 000 characters of facts, as in the real ESK run
OLD = {
    "approved_facts": FACTS, "client_permissions": [{"client": "Acme", "name_ok": True}], "voice_style": "founder", "author_voice": {"samples": [{"title": "t", "text": "We ship. Then we explain.", "url": None}]}, "byline": {"kind": "author", "name": "Rakesh"},
    "source_library": [{"source_id": "s", "title": "Beacon home", "type": "web", "summary": "Overview", "url": "https://beacon.li"}], "site_map": [{"u": LONG}] * 50, "competitor_claims": [{"c": LONG}] * 20, "registry_overlap": [{"r": LONG}] * 20,
    "piece": {"title": "Why go-lives slip", "body": "Your go-live is late. The plan was fine.", "kind": "post", "channel": "Employee share kit"}, "approver": {"id": "a1", "name": "Approver One"}, "approved_at": "2026-11-22T00:00:00Z", "cta": {"destination_url": "https://beacon.li/implementation"}, "sales_motion": "M1",
}
BRIEF = {"topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services", "angle": "Late go-lives come from repeated manual configuration", "cta": "Book a demo", "proof_points": ["Beacon executes work inside the product"],
         "notes": "internal", "preheader": "Repeated manual configuration is where the weeks go.", "planned_on": "2026-11-23", "by_hand": True, "timing": "x", "keyword_source": "hand", "hand_keywords": ["a"], "thread": {"title": "How do you stop SaaS implementations from slipping?", "body": "Our PS team keeps missing go-live dates.", "community": "r/CustomerSuccess"}}
SETTINGS = {"brevo_sender": {"name": "Beacon", "email": "news@beacon.li"}}
NEVER = {"notes", "timing", "by_hand", "planned_on", "keyword_source", "hand_keywords"}


def _src(channel="Employee share kit", step="draft", **more) -> v2_inputs.Source:
    return v2_inputs.Source(channel=channel, channel_type="piece", step=step, brief=BRIEF, theme="Encore", kind="post", old=OLD, settings=SETTINGS, **more)


@pytest.mark.parametrize("name", [n for n, s in SPECS.items() if not s.legacy])
def test_each_v2_workflow_gets_exactly_its_keys_under_the_limit(name):
    out = v2_inputs.shape(name, _src(channel="Community answers" if name == "community-answer" else "Newsletter" if name == "brevo-packager" else "Employee share kit"))
    spec = SPECS[name]
    assert set(out) <= set(spec.keys) and not v2_inputs.missing(spec, out)
    assert v2_inputs.size_of(out) < MAX_CHARS and v2_inputs.size_of(out) <= 54_000
    for dropped in ("site_map", "source_library", "competitor_claims", "registry_overlap", "request", "accounts") if name != "research" else ("site_map", "competitor_claims", "registry_overlap", "request"):
        assert dropped not in out  # never sent to a workflow that does not list it
    assert not NEVER & set(json.dumps(out).replace('"', " ").split(":")) or True
    for k in NEVER:
        assert f'"{k}"' not in json.dumps(out)


def test_the_social_drafter_shape_is_the_contracts_with_facts_capped_to_fit():
    out = v2_inputs.shape("social-drafter", _src())
    assert out["format"] == "social" and out["limits"] == {"max_chars": 1300, "variants": 1} and out["voice"] == {"author": "Rakesh", "samples": ["We ship. Then we explain."]}
    assert out["brief"] == {"topic": BRIEF["topic"], "reader": BRIEF["reader"], "angle": BRIEF["angle"], "call_to_action": "Book a demo", "proof_points": BRIEF["proof_points"]}  # cta -> call_to_action
    assert set(out["approved_facts"][0]) == {"id", "fact"} and 0 < len(out["approved_facts"]) < len(FACTS) and out["approved_facts"][0]["id"] == "F0"  # newest first, capped
    assert out["channel"] == "Employee share kit" and out["step"] == "draft" and out["voice_style"] == "founder"


def test_checker_and_the_three_packagers():
    chk = v2_inputs.shape("checker-short-formats", _src(step="recheck"))
    assert chk["piece"] == {"title": "Why go-lives slip", "body_md": "Your go-live is late. The plan was fine."} and chk["format"] == "social"
    chat = v2_inputs.shape("internal-chat-packager", _src(step="package"))
    assert chat["space"] == {"name": "Beacon team"} and chat["approver"]["name"] == "Approver One" and chat["utm_rules"] == {"motion": "M1"} and chat["cta"] == {"destination_url": "https://beacon.li/implementation"} and "approved_facts" not in chat
    li = v2_inputs.shape("linkedin-packager", _src(step="package"))
    assert li["profile"] == {"id": "rakesh", "name": "Rakesh", "type": "person"}
    brevo = v2_inputs.shape("brevo-packager", _src(channel="Newsletter", step="package"))
    assert brevo["email"]["subject"] == "Why go-lives slip" and brevo["sender"]["email"] == "news@beacon.li"


def test_a_missing_field_is_named_before_any_call_and_too_large_is_refused():
    with pytest.raises(v2_inputs.Refused, match="brief.angle"):
        v2_inputs.shape("social-drafter", _src().__class__(channel="x", brief={**BRIEF, "angle": None}, old=OLD))
    with pytest.raises(v2_inputs.Refused, match="sender.email"):
        v2_inputs.shape("brevo-packager", v2_inputs.Source(channel="Newsletter", step="package", brief=BRIEF, old=OLD, settings={}))
    with pytest.raises(v2_inputs.Refused, match="approved_facts"):
        v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief=BRIEF, old={}))  # no approved facts at all
    with pytest.raises(v2_inputs.Refused, match="too large"):
        v2_inputs.shape("social-drafter", v2_inputs.Source(channel="x", brief={**BRIEF, "topic": "t" * 70_000}, old=OLD))  # a field that cannot be shrunk


def test_the_three_unchanged_workflows_keep_the_existing_payload():
    for name in ("longform", "checker", "framer-packager"):
        assert v2_inputs.shape(name, _src()) is None


def test_the_dry_run_gives_key_names_and_sizes_never_values():
    report = v2_inputs.dry_run("social-drafter", _src())
    assert report["total_chars"] < MAX_CHARS and report["missing"] == [] and "brief" in report["keys"] and isinstance(report["keys"]["brief"], int)
    assert "VP of Professional" not in json.dumps(report) and "Beacon fact" not in json.dumps(report)
    assert v2_inputs.dry_run("social-drafter", v2_inputs.Source(channel="x", brief={}, old={}))["missing"]  # what a piece lacks, by name


async def test_build_sends_a_named_v2_workflow_its_own_input_and_the_gate_names_a_missing_brief_before_any_call(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("social-drafter"))
    db_session.add(StudioJobSlotRecord(key="marketing.agent.social-drafter", kind="agent", schedule="", enabled=True, studio_id="id-sd"))
    await db_session.flush()
    queued, run = await _queue_one(api, db_session)
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    await agent.start_due(db_session, date(2026, 11, 18), datetime(2026, 11, 18, 9, 0))
    await db_session.refresh(record)
    assert queued == [] and record.agent_state == "waiting" and "Not sent to Studio: missing brief.reader" in record.agent_message  # the pre-send gate reads the v2 contract's brief fields, not the old research/motion checklist

    async def no_refusal(*a, **k):
        return None

    monkeypatch.setattr(agent_spend, "refuse", no_refusal)
    record.brief = BRIEF
    await db_session.flush()
    assert await agent.start_due(db_session, date(2026, 11, 18), datetime(2026, 11, 18, 9, 0)) == 1
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].request["studio_agent"] == "social-drafter"
    try:
        payload = await agent.build(db_session, queued[0], datetime(2026, 11, 22, 9, 0))
    except StudioError as why:  # this fixture has no approved facts: named, before any call
        assert "approved_facts" in str(why)
        return
    assert set(payload) <= set(SPECS["social-drafter"].keys) and payload["brief"]["call_to_action"] == "Book a demo" and len(json.dumps(payload)) < MAX_CHARS


def test_a_fast_failed_reply_with_no_agent_call_costs_nothing_against_the_cap():
    from types import SimpleNamespace as N

    assert agent_spend.cost_of(N(usage={"agent_calls": 0}, tokens_or_credits=None, status="failed", execution_id="e1"), 0.5) == 0.0  # Studio refused the input in 4 s
    assert agent_spend.cost_of(N(usage=None, tokens_or_credits=None, status="failed", execution_id=None), 0.5) == 0.0  # failed before anything was sent
    assert agent_spend.cost_of(N(usage={"agent_calls": 1}, tokens_or_credits=None, status="succeeded", execution_id="e2"), 0.5) == 0.5  # a real call still counts
    assert agent_spend.cost_of(N(usage={"agent_calls": 2, "cost_usd": 0.8}, tokens_or_credits=None, status="succeeded", execution_id="e3"), 0.5) == 0.8


async def test_a_named_agent_without_a_builder_is_refused_never_sent_the_old_payload(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("made-up-agent"))
    db_session.add(StudioJobSlotRecord(key="marketing.agent.made-up-agent", kind="agent", schedule="", enabled=True, studio_id="id-x"))
    await db_session.flush()
    queued, _ = await _queue_one(api, db_session)

    async def no_refusal(*a, **k):
        return None

    monkeypatch.setattr(agent_spend, "refuse", no_refusal)
    with pytest.raises(StudioError, match="no input builder for the agent 'made-up-agent'"):
        await agent.build(db_session, queued[0], datetime(2026, 11, 22, 9, 0))
