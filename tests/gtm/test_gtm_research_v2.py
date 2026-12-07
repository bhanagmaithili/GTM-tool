"""Research by the Studio v2 Research agent for a Plan slot, on a REAL named binding (slot marketing.agent.research, a fake Studio): the input keys and size from a real slot, the answer into the keyword set (suggested), up to 5 themes and the sources, the setting OFF = no call,
a person's button works whatever the setting says, and the test agent never calls Studio."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from gtm.modules.content_plan import research, research_agent
from gtm.modules.content_sequences import agent, agent_spend
from gtm.modules.content_sequences.v2_specs import SPECS
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.secrets import seal
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot
from tests.gtm.test_gtm_content_named_agent_routing import NOW, FakeStudio
from tests.gtm.test_gtm_content_sequence_agent import _slots

ENVELOPE = {"workflow": "Mkt v2 Research", "crm_run_id": "r1", "status": "succeeded", "errors": [], "contract_version": "1.0", "usage": {"agent_calls": 1}, "result": {
    "keywords": [{"keyword": "why SaaS implementations run late", "intent": "problem", "priority": "high", "why": "Core topic phrase."}, {"keyword": "implementation delays", "intent": "problem", "priority": "medium", "why": "Variant"}],
    "questions": ["Why do our enterprise implementations keep running past the committed date?", "How do we cut manual configuration?", "Which phase slips most?"],
    "sources": [{"title": "Beacon home", "url": "https://beacon.li", "why": "Only source supplied.", "in_input": True}],
    "gaps": ["No third-party source on the causes of late SaaS implementations.", "No benchmark for typical delay.", "Gap three", "Gap four"], "open_questions": ["Can you supply analyst reports?"]}}


async def _slot(session, monkeypatch, research_agent_name="research"):
    steps = [{"kind": "theme_request"}, {"kind": "agent", "label": "Research", "agent_action": "research", "studio_agent": research_agent_name}, {"kind": "agent", "label": "Draft", "agent_action": "draft", "studio_agent": "real"}, {"kind": "review"}]
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"), ("research", "Research"), ("real", "Real")))
    for name in ("research", "real"):
        session.add(StudioJobSlotRecord(key=f"marketing.agent.{name}", kind="workflow", enabled=True, webhook_sealed=seal(f"https://studio.test/{name}"), schedule=""))
    owner, _, row, run = await _channel_slot(session)
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": steps, "agent_mode": "live"}, "sections": {"Identity": {"what_for": "Be found by implementation leaders"}}}
    await _slots(session)
    settings = await agent.load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True, agent_spend.KEY: {"daily_usd": 1000, "estimate_usd": 0.5}}
    run.slot_state, run.agent_state, run.piece_id, run.theme = "to_plan", None, None, None
    run.brief = {**(run.brief or {}), "topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services"}
    await session.flush()
    return run


async def _studio_rows(session):
    return list((await session.scalars(select(StudioRunRecord))).all())


async def test_the_input_is_the_contracts_keys_for_a_real_slot_and_under_the_limit(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    assert await research_agent.start(db_session, run, NOW, person=True) is None
    studio = (await _studio_rows(db_session))[-1]
    assert studio.job_slot == "marketing.agent.research" and studio.request["stage"] == "research" and studio.request["studio_agent"] == "research"
    payload = await agent.build(db_session, studio, NOW)
    assert set(payload) <= set(SPECS["research"].keys) and payload["format"] == "research" and payload["brief"]["topic"].startswith("Why enterprise") and payload["brief"]["reader"] == "VP of Professional Services"
    assert payload["limits"] == {"max_keywords": 20, "max_sources": 8} and len(str(payload)) < 60_000
    assert run.brief["research"]["state"] == "running"


async def test_the_answer_becomes_a_suggested_keyword_set_up_to_five_themes_and_the_sources(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await research_agent.start(db_session, run, NOW, person=True)
    studio = (await _studio_rows(db_session))[-1]
    await runs._start(db_session, studio, FakeStudio(), NOW)
    await runs.finish(db_session, studio, status="succeeded", output=ENVELOPE, error=None, now=NOW)
    await db_session.flush()
    await db_session.refresh(run)
    row = await research.get_set(db_session, run.id)
    assert row.state == "suggested" and [k["keyword"] for k in row.keywords][0] == "why SaaS implementations run late" and row.keywords[0]["source"] == "research" and row.keywords[0]["why"] == "Core topic phrase."
    view = research_agent.slot_view(run)
    assert view["research_status"] == "done" and len(view["research_themes"]) == 5 and view["research_themes"][0].startswith("Why do our enterprise") and view["research_sources"][0]["url"] == "https://beacon.li"
    # the researcher's approved set is never overwritten
    row.state = "approved"
    again = await _studio_for_again(db_session, run)
    await runs.finish(db_session, again, status="succeeded", output={**ENVELOPE, "result": {**ENVELOPE["result"], "keywords": [{"keyword": "other", "intent": "x", "priority": "low", "why": "y"}]}}, error=None, now=NOW)
    await db_session.flush()
    assert (await research.get_set(db_session, run.id)).keywords[0]["keyword"] == "why SaaS implementations run late"


async def _studio_for_again(session, run):
    for row in (await _studio_rows(session)):
        row.status = "succeeded"
    run.brief = {**run.brief, "research": {"state": "done"}}
    await session.flush()
    await research_agent.start(session, run, NOW, person=True)
    return (await _studio_rows(session))[-1]


async def test_a_failed_answer_is_said_on_the_slot_in_plain_words(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await research_agent.start(db_session, run, NOW, person=True)
    studio = (await _studio_rows(db_session))[-1]
    await runs.finish(db_session, studio, status="failed", output=None, error="input: too large (92093 characters, max 60000)", now=NOW)
    await db_session.flush()
    view = research_agent.slot_view(run)
    assert view["research_status"] == "failed" and "too large" in view["research_note"] and "Run research now" in view["research_note"] and await research.get_set(db_session, run.id) is None


async def test_the_setting_off_makes_no_call_on_a_new_slot_and_on_makes_exactly_one(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await research_agent.maybe_auto(db_session, run, NOW)
    assert await research_agent.auto_on(db_session) is False and await _studio_rows(db_session) == []  # ships OFF
    await research_agent.set_auto(db_session, True)
    await research_agent.maybe_auto(db_session, run, NOW)
    await research_agent.maybe_auto(db_session, run, NOW)  # the same slot again: still one run
    rows = await _studio_rows(db_session)
    assert len(rows) == 1 and rows[0].request["stage"] == "research"


async def test_a_person_can_always_press_the_button_but_the_test_agent_never_calls_studio(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch, research_agent_name="stub (test)")
    assert (await research_agent.why_not(db_session, run)) and "test agent" in (await research_agent.why_not(db_session, run))
    with pytest.raises(Unprocessable):
        await research_agent.start(db_session, run, NOW, person=True)
    await research_agent.set_auto(db_session, True)
    await research_agent.maybe_auto(db_session, run, NOW)
    assert await _studio_rows(db_session) == []  # stub unchanged: no Studio row at all, even with the setting ON


async def test_the_setting_is_the_ceos_and_run_research_now_is_a_planners_and_refuses_with_a_reason(api, db_session, monkeypatch):
    from tests.gtm.test_gtm_marketing_control import _person

    run = await _slot(db_session, monkeypatch, research_agent_name="stub (test)")
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    _, nobody = await _person(db_session, "sales")
    url = "/api/v2/content-plan/research-auto"
    assert (await api.get(url, headers=ceo)).json() == {"on": False}  # ships OFF
    assert (await api.put(url, headers=raghav, json={"on": True})).status_code == 403  # a marketing admin may read it, only the CEO changes it
    assert (await api.put(url, headers=nobody, json={"on": True})).status_code == 403
    assert (await api.put(url, headers=ceo, json={"on": True})).json() == {"on": True} and (await api.get(url, headers=ceo)).json() == {"on": True}
    assert (await api.put(url, headers=ceo, json={"on": False})).json() == {"on": False}
    refused = await api.post(f"/api/v2/content-plan/slots/{run.id}/research/run", headers=ceo)
    assert refused.status_code in (409, 422) and "test agent" in refused.text  # the stub never calls Studio: the reason, in words
    assert await _studio_rows(db_session) == []


async def test_the_researcher_sets_the_topic_and_questions_on_the_brief_and_a_started_slot_is_left_alone(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await research.set_topic(db_session, run, "  Why go-lives   slip ", ["What delays go-lives?", "What delays go-lives? ", "  "])
    assert run.brief["topic"] == "Why go-lives slip" and run.brief["questions"] == ["What delays go-lives?"] and run.brief["reader"] == "VP of Professional Services"
    await research.set_topic(db_session, run, None, None)  # nothing sent: nothing changes
    assert run.brief["topic"] == "Why go-lives slip" and run.brief["questions"] == ["What delays go-lives?"]
    with pytest.raises(Unprocessable):
        await research.set_topic(db_session, run, None, ["x" * 301])
    run.slot_state = "triggered"
    with pytest.raises(Conflict):
        await research.set_topic(db_session, run, "Another", None)
