"""Phase 2 pilot, hand A: the AI-answers tracking and Audit setup sections (only working fields), read-only values, the audit's owner / output-goal rules, preflight and the two templates."""
from __future__ import annotations

from gtm.modules.marketing_plan import channel_ready, channel_template, setup_spec, workflows_phase2
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded


def _fields(detail, section):
    return {f["key"]: f for s in detail["sections"] if s["name"] == section for f in s["fields"]}


async def test_the_audit_section_shows_only_working_fields_and_the_tracking_section_only_its_five(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    audit = (await api.get(f"{BASE}/channels/{(await _channel(db_session, 'Technical SEO')).id}", headers=ceo)).json()
    assert list(_fields(audit, "Audit")) == ["property", "run", "min_severity", "fix_owner"]
    assert [o["value"] for o in _fields(audit, "Audit")["run"]["options"]] == ["weekly", "monthly"]
    tracking = (await api.get(f"{BASE}/channels/{(await _channel(db_session, 'AI answers')).id}", headers=ceo)).json()
    assert list(_fields(tracking, "AI-answers tracking")) == ["prompts_watched", "read_every", "engines", "competitors", "gap_is"]
    engines = {o["value"]: o["disabled"] for o in _fields(tracking, "AI-answers tracking")["engines"]["options"]}
    assert engines["Perplexity"] and engines["Gemini"] and not engines["ChatGPT"]
    track = _fields(tracking, "AI-answers tracking")
    assert [o["reason"] for o in track["engines"]["options"] if o["value"] == "Gemini"] == ["Perplexity and Gemini are not in BeaconTrack today."]
    assert track["prompts_watched"]["read_only"] and track["prompts_watched"]["source"] == "BeaconTrack" and not track["competitors"]["read_only"]
    assert _fields(audit, "Audit")["property"]["source"] == "Connections"
    assert "Notifications" not in [s["name"] for s in audit["sections"]]  # nothing in it works for an audit: not shown
    assert {r["section"] for r in tracking["preflight"]} == {"AI-answers tracking"} and {r["section"] for r in audit["preflight"]} == {"Audit"}


async def test_a_read_only_field_shows_its_computed_value_and_refuses_a_write(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "AI answers")
    url = f"{BASE}/channels/{channel.id}/setup"
    refused = await api.put(url, json={"sections": {"AI-answers tracking": {"prompts_watched": "9"}}}, headers=ceo)
    assert refused.status_code == 422 and "is read from BeaconTrack" in refused.text
    assert workflows_phase2.preflight("nothing") == []
    values = next(s for s in (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()["sections"] if s["name"] == "AI-answers tracking")["values"]
    assert values["prompts_watched"] == ""  # not connected: blank, never invented
    ok = await api.put(url, json={"sections": {"AI-answers tracking": {"competitors": "Acme, Globex", "engines": ["ChatGPT", "Claude"]}}}, headers=ceo)
    assert ok.status_code == 200
    bad = await api.put(url, json={"sections": {"AI-answers tracking": {"engines": ["Gemini"]}}}, headers=ceo)
    assert bad.status_code == 422


async def test_the_audit_saves_its_fix_owner_as_its_owner_needs_no_output_goal_and_waits_for_preflight(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    anita, _ = await _person(db_session, "marketing", name="Anita")
    channel = await _channel(db_session, "Technical SEO")
    url = f"{BASE}/channels/{channel.id}/setup"
    done = await api.put(url, json={"sections": {"Audit": {"run": "monthly", "min_severity": "high", "fix_owner": str(anita)}}}, headers=ceo)
    assert done.status_code == 200 and done.json()["channel"]["owner"]["name"] == "Anita"
    assert (await api.put(url, json={"sections": {"Audit": {"run": "daily"}}}, headers=ceo)).status_code == 422
    row = await db_session.get(ChannelRecord, channel.id)
    await db_session.refresh(row)
    gaps = channel_ready.all_gaps(row)
    assert "output goal" not in gaps and "owner" not in gaps
    assert "audit inputs (preflight must pass)" in gaps  # B and C have not shipped their dry runs: every row says to_build
    detail = done.json()
    assert [r["state"] for r in detail["preflight"]] == ["to_build"] * 4


def test_the_two_templates_have_the_pilot_steps_and_the_automatic_ones_are_not_a_persons():
    ai = channel_template.defaults_for("ai_answers").steps
    assert [s.label for s in ai] == ["Gap analysis", "Topic and brief", "Draft", "Author review", "Approval", "Publish", "Track results"]
    assert [(s.who, s.agent_action) for s in ai if s.label in ("Gap analysis", "Draft", "Track results")] == [("agent", "gap"), ("agent", "draft"), ("agent", "none")]
    audit = channel_template.defaults_for("audit").steps
    assert [s.label for s in audit] == ["Run the audit", "Triage findings", "Fix", "Re-check"]
    assert [s.who for s in audit] == ["agent", "person", "person", "agent"]
    assert [o[0] for o in setup_spec.AUDIT[2].options] == ["low", "medium", "high"]
