"""Call and meeting prep: built on what we already know, every fact cited, rewritten only when they do something new."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.research import call as call_prep
from gtm.modules.research import meeting as meeting_prep
from gtm.modules.research import runs, views
from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.sources import Registry
from gtm.modules.sales_library.models import BeaconFactsRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_research import NEWS, PAGE, FakeClient


def claim(text: str, *sources: str) -> dict:
    return {"text": text, "sources": list(sources)}


@asynccontextmanager
async def _same(session):
    yield session


async def _world(db_session):
    rep = await make_user(db_session, role="sdr", name="Sam SDR")
    account = await make_account(db_session, name="Appian", domain="appian.com")
    dana = await make_prospect(db_session, account, first_name="Dana", last_name="Whitfield", title="VP Professional Services", email="dana@appian.example")
    return rep, account, dana, Actor(user_id=rep, email="sam@beacon.li", name="Sam SDR", role="sdr")


async def test_a_follow_up_builds_on_the_last_conversation_and_cites_it(db_session, monkeypatch):
    rep, _, dana, actor = await _world(db_session)
    now = utc_now_naive()
    talked = await add_activity(db_session, contact_id=dana, type="call", call_outcome="connected", call_duration=400, created_by_id=rep,
                                content="Requirements take 4-6 weeks. Agreed to a demo with Priya.", created_at=now - timedelta(days=2))  # fmt: skip
    handed = {
        "call_type": "follow_up", "glance": claim("Dana Whitfield, VP PS. Q2 services +20%.", PAGE), "goal": "Confirm who owns the budget.",
        "opener": "Dana, last time you said requirements take 4-6 weeks. Still true?", "problem": "Weeks go to requirements. Do any of those land?",
        "questions": [{"ask": "Who signs off?", "kind": "qualify"}],
        "objections": [{"they_say": f"Objection {n}", "respond": "Fair.", "then_ask": "Why?", "sources": []} for n in range(5)],
        "ask": "A working session next Tuesday.", "guardrails": [],
        "last_time": {"when": "Call on 26 Oct", "their_words": [claim("Requirements take 4-6 weeks.", f"crm:activity:{talked}")],
                      "commitments": [{"who": "us", "what": "Send the HighRadius case study", "status": "overdue", "sources": [f"crm:activity:{talked}"]}],
                      "open_loops": ["Who owns the budget"], "changed": []},
        "talking_points": [], "battle_cards": [], "voicemail": "",
    }  # fmt: skip
    client = FakeClient(handed, tool="hand_in_call_prep")
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    brief, _ = await runs.start(db_session, "call", rep, prospect_id=dana)

    await call_prep.prepare(lambda: _same(db_session), brief.id, dana, actor)

    row = await db_session.get(ResearchBrief, brief.id)
    content = row.content
    assert row.status == "ready" and content["call_type"] == "follow_up" and (content["call_number"], content["conversations"]) == (2, 1)
    assert len(content["objections"]) == 3  # the three most likely, no more
    assert content["last_time"]["commitments"][0]["status"] == "overdue" and content["last_time"]["their_words"][0]["cites"]
    kinds = {source["kind"] for source in row.sources}
    assert kinds == {"web", "crm"} and any(source["ref"] and source["ref"]["type"] == "prospect" for source in row.sources)
    prompt = client.requests[0]["messages"][0]["content"]
    assert "call number 2" in prompt and "follow-up call" in prompt and "Requirements take 4-6 weeks" in prompt
    assert [t["name"] for t in client.requests[0]["tools"]][-1] == "hand_in_call_prep" and client.requests[0]["output_config"]["effort"] == "medium"


async def test_a_prep_holds_through_our_own_dials_and_goes_stale_when_they_reply(db_session):
    rep, _, dana, _ = await _world(db_session)
    now = utc_now_naive()
    brief, _ = await runs.start(db_session, "call", rep, prospect_id=dana)
    await runs.finish(db_session, brief.id, content={}, sources=[], model="claude-opus-5-5", searches=0, cost=0)
    await add_activity(db_session, contact_id=dana, type="call", call_outcome="no_answer", created_by_id=rep, created_at=now + timedelta(minutes=5))
    await db_session.commit()
    assert call_prep.fresh(brief, await call_prep.last_heard(db_session, dana, now + timedelta(hours=1)))
    await add_activity(db_session, contact_id=dana, type="email", email_from="dana@appian.example", email_subject="Re: demo", created_at=now + timedelta(minutes=30))
    await db_session.commit()
    assert not call_prep.fresh(brief, await call_prep.last_heard(db_session, dana, now + timedelta(hours=1)))


async def test_meeting_prep_keeps_only_proof_that_cites_beacon_knowledge(db_session, monkeypatch):
    rep, account, dana, actor = await _world(db_session)
    meeting = await insert_row(db_session, "meetings", title="Delivery demo", company_id=account, scheduled_at=utc_now_naive() + timedelta(days=1),
                               manually_linked=False, attendees=[{"name": "Dana Whitfield", "email": "dana@appian.example", "contact_id": str(dana)}])  # fmt: skip
    handed = {
        "why_they_came": claim("Dana asked for a demo.", NEWS), "goal": "Agree a pilot.", "learn": "Who owns the budget.", "risk": "Build in-house.",
        "attendees": [{"name": "Dana Whitfield", "role": "VP PS", "background": [claim("Joined in 2024.", "https://made-up.example")], "told_us": [],
                       "focus": "Margin.", "prospect": f"crm:prospect:{dana}"}],
        "missing_roles": ["Economic buyer"], "situation": [], "hypotheses": [], "agenda": [{"minutes": 45, "item": "Demo"}], "agenda_to_send": "",
        "discovery": [], "gaps": [], "talk_track": "", "demo": [], "objections": [], "competition": [],
        "proof": [{"customer": "HighRadius", "result": "88% faster", "sources": []}, {"customer": "Invented Inc", "result": "10x", "sources": ["https://made-up.example"]}],
        "success": ["A pilot booked"],
    }  # fmt: skip
    monkeypatch.setattr(ai, "claude_client", lambda: FakeClient(handed, tool="hand_in_meeting_prep"))
    brief, _ = await runs.start(db_session, "meeting", rep, meeting_id=meeting)

    await meeting_prep.prepare(lambda: _same(db_session), brief.id, meeting, actor)

    view = await views.meeting(db_session, meeting)
    assert view.brief is not None and view.brief.proof == []  # neither proof point cites anything the run saw
    assert view.brief.attendees[0].background[0].cites == [] and view.brief.attendees[0].prospect is not None


async def test_meeting_prep_is_given_what_the_agents_know(db_session, monkeypatch):
    rep, account, dana, actor = await _world(db_session)
    now = utc_now_naive()
    deal = await make_deal(db_session, account, assigned_to_id=rep)
    meeting = await insert_row(db_session, "meetings", title="Delivery demo", company_id=account, deal_id=deal, scheduled_at=now + timedelta(days=1), status="scheduled", manually_linked=False,
                               attendees=[{"name": "Dana Whitfield", "email": "dana@appian.example", "contact_id": str(dana)}])  # fmt: skip
    db_session.add(SourcingAccountRecord(company_name="Appian", domain="appian.com", section="sales", company_id=account, motion="M1", lead_package="Implementation", is_test=False, status="backlog", research={"verdict": "Target", "tier": "A", "icp_fit": 8, "icp_why": "Services heavy.", "intent_why": "Hiring PS leads."}))
    db_session.add(IntentSignalRecord(company_id=account, domain="appian.com", source="exa", type="hiring", polarity="positive", detail="Hiring a VP of Delivery", source_url="https://appian.example/jobs", created_at=now - timedelta(days=2)))
    db_session.add(DealStateRecord(deal_id=deal, deal_note={"stands": "Waiting on their CFO."}, assessment={"learned": "Budget is in Q1."}, answers=[{"answer": "Workday"}]))
    db_session.add(CommitmentRecord(deal_id=deal, owner_side="beacon", text="Send the ROI by Friday", status="open"))
    db_session.add(BeaconFactsRecord(version=9001, facts=[{"category": "Security", "claim": "SOC 2 Type II."}], fx={}))
    await db_session.flush()
    monkeypatch.setattr(ai, "claude_client", lambda: None)

    row = (await db_session.execute(select(meeting_prep._meetings).where(meeting_prep._meetings.c.id == meeting))).first()
    registry = Registry()
    facts, _ = await meeting_prep._facts(db_session, row, actor, registry)

    for said in ("Services heavy.", "Hiring PS leads.", "Motion: M1", "Hiring a VP of Delivery", "Waiting on their CFO.", "Budget is in Q1.", "Workday", "Send the ROI by Friday", "SOC 2 Type II."):
        assert said in facts
    # What it's handed can be cited, and a citation of anything else is dropped.
    assert registry.cite([f"crm:deal:{deal}", f"crm:account:{account}", "https://appian.example/jobs", "https://made-up.example"]) == [1, 2, 3]


async def test_the_prep_endpoints_start_one_run_and_say_why_it_failed(api, db_session):
    rep, account, dana, _ = await _world(db_session)
    token = token_for(rep, "sdr")
    empty = (await api.get(f"/api/v2/calls/prep/{dana}", headers=bearer(token))).json()
    assert empty["run"] is None and empty["brief"] is None and empty["fresh"] is False
    started = await api.post(f"/api/v2/calls/prep/{dana}", headers=bearer(token))
    assert started.status_code == 202
    after = (await api.get(f"/api/v2/calls/prep/{dana}", headers=bearer(token))).json()
    assert after["run"]["status"] == "failed" and "AI" in after["run"]["error"]  # no key in tests
    meeting = await insert_row(db_session, "meetings", title="Demo", company_id=account, scheduled_at=utc_now_naive() + timedelta(days=2), manually_linked=False, attendees=[{"email": "dana@appian.example"}])
    assert (await api.post(f"/api/v2/meetings/{meeting}/prep", headers=bearer(token))).status_code == 202
    assert (await api.get(f"/api/v2/meetings/{meeting}/prep", headers=bearer(token))).json()["run"]["status"] == "failed"
    assert (await api.get(f"/api/v2/calls/prep/{uuid.uuid4()}", headers=bearer(token))).status_code == 404
    assert (await api.get(f"/api/v2/meetings/{uuid.uuid4()}/prep", headers=bearer(token))).status_code == 404


async def test_admins_see_every_run_who_asked_for_what_and_its_cost(api, db_session):
    rep, account, dana, _ = await _world(db_session)
    admin = await make_user(db_session, role="admin")
    brief, _ = await runs.start(db_session, "call", rep, prospect_id=dana)
    await runs.finish(db_session, brief.id, content={}, sources=[], model="claude-opus-5-5", searches=3, cost=0.29)
    research, _ = await runs.start(db_session, "account", admin, account_id=account)
    await runs.fail(db_session, research.id, "The AI declined to research this one.", searches=1, cost=0.05)

    body = (await api.get("/api/v2/assistant/usage", headers=bearer(token_for(admin, "admin")))).json()

    rows = {(row["label"], row["subject"]): row for row in body["runs"]}
    call = rows[("Call prep", "Dana Whitfield")]
    assert (call["user"]["name"], call["status"], call["searches"], call["cost_usd"]) == ("Sam SDR", "ready", 3, 0.29)
    assert call["subject_type"] == "prospect" and call["subject_id"] == str(dana)
    assert rows[("Account research", "Appian")]["status"] == "failed"
    assert (await api.get("/api/v2/assistant/usage", headers=bearer(token_for(rep, "sdr")))).status_code == 403
