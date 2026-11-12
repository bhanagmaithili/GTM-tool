"""Meetings: upcoming, needing an outcome and past; filters; one meeting with who's in the room, prep and outcome."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.dealcycle.models import DealStateRecord, MeetingStateRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.meetings.levels import seniority, suggest_level
from gtm.modules.research.models import ResearchBrief
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _meeting(session, title, **columns):
    now = utc_now_naive()
    values = {"status": "scheduled", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": now, "updated_at": now, **columns}
    for key in ("attendees", "research_data"):
        if key in values and not isinstance(values[key], str):
            values[key] = json.dumps(values[key])
    return await insert_row(session, "meetings", title=title, **values)


async def _list(api, user, role="ae", **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return (await api.get(f"/api/v2/meetings?{query}", headers=bearer(token_for(user, role)))).json()


async def test_meetings_split_into_upcoming_needing_an_outcome_and_past(api, db_session):
    me, other = await make_user(db_session, role="ae"), await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Split Co", domain="split.example", assigned_to_id=me)
    deal = await make_deal(db_session, account, assigned_to_id=me)
    elsewhere = await make_account(db_session, name="Their Co", domain="their.example", assigned_to_id=other)
    now = utc_now_naive()
    mine = {"company_id": account, "deal_id": deal, "owner_user_id": other, "attendees": [{"email": "buyer@split.example"}]}
    later = await _meeting(db_session, "Demo next week", scheduled_at=now + timedelta(days=2), **mine)
    live = await _meeting(db_session, "Happening now", scheduled_at=now - timedelta(minutes=30), **mine)
    ended = await _meeting(db_session, "This morning", scheduled_at=now - timedelta(hours=3), **mine)
    old = await _meeting(db_session, "A month ago", scheduled_at=now - timedelta(days=30), **mine)
    held = await _meeting(db_session, "Held", scheduled_at=now - timedelta(days=2), status="completed", **mine)
    called_off = await _meeting(db_session, "Called off", scheduled_at=now + timedelta(days=1), status="cancelled", **mine)
    theirs = await _meeting(db_session, "Someone else's", scheduled_at=now + timedelta(days=1), owner_user_id=other, company_id=elsewhere, attendees=[{"email": "buyer@their.example"}])
    internal = await _meeting(db_session, "Team sync", scheduled_at=now + timedelta(days=1), owner_user_id=me, is_internal=True)

    upcoming = await _list(api, me)
    assert [m["id"] for m in upcoming["items"]] == [str(live), str(later)]
    assert upcoming["counts"] == {"upcoming": 2, "needs_outcome": 1, "past": 4} and upcoming["next"]["id"] == str(live)
    assert [m["id"] for m in (await _list(api, me, view="needs_outcome"))["items"]] == [str(ended)]
    assert [m["id"] for m in (await _list(api, me, view="past"))["items"]] == [str(called_off), str(ended), str(held), str(old)]
    assert str(theirs) in {m["id"] for m in (await _list(api, me, scope="team"))["items"]}
    assert str(theirs) not in {m["id"] for m in upcoming["items"]}
    assert [m["id"] for m in (await _list(api, me, internal="only"))["items"]] == [str(internal)]
    # The page can ask for the rows and the extras separately: together they are what one plain request returns.
    rows, extras = await _list(api, me, part="list"), await _list(api, me, part="summary")
    assert rows["items"] == upcoming["items"] and rows["total"] == upcoming["total"] == 2
    assert rows["counts"] == {"upcoming": 0, "needs_outcome": 0, "past": 0} and rows["next"] is None and rows["review_soon"] == 0
    assert extras["items"] == [] and extras["counts"] == upcoming["counts"] and extras["next"]["id"] == str(live)
    assert extras["review_soon"] == upcoming["review_soon"] and extras["needs_account_soon"] == upcoming["needs_account_soon"]
    item = upcoming["items"][1]
    assert item["rep"]["id"] == str(me) and item["account"]["name"] == "Split Co" and item["deal"]["stage"] == "demo_done"


async def test_filters_search_types_levels_prep_and_the_24_hour_review(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Filter Co", domain="filter.example", assigned_to_id=me)
    deal = await make_deal(db_session, account, assigned_to_id=me)
    soon = utc_now_naive() + timedelta(hours=5)
    briefed = await _meeting(db_session, "Briefed demo", scheduled_at=soon, company_id=account, deal_id=deal, meeting_type="demo", call_level="L2", attendees=[{"email": "pat@filter.example"}])
    db_session.add(DealStateRecord(deal_id=deal, brief="Ready.", brief_at=utc_now_naive() + timedelta(minutes=1)))
    await db_session.flush()
    unlinked = await _meeting(db_session, "No deal yet", scheduled_at=soon, company_id=account, owner_user_id=me,
                              attendees=[{"name": "Ana", "email": "ana@buyer.example"}])  # fmt: skip

    async def ids(**params):
        return [m["id"] for m in (await _list(api, me, **params))["items"]]

    assert await ids(q="buyer.example") == [str(unlinked)]
    assert await ids(type="demo") == [str(briefed)]
    assert await ids(level="none") == [str(unlinked)]
    assert await ids(prep="ready") == [str(briefed)] and await ids(prep="missing") == []
    assert await ids(prep="review") == [str(unlinked)]
    body = await _list(api, me)
    assert body["review_soon"] == 1
    assert {m["id"]: m["needs_review"] for m in body["items"]} == {str(briefed): False, str(unlinked): True}
    assert (await api.get("/api/v2/meetings?rep=nobody", headers=bearer(token_for(me, "ae")))).status_code == 400


async def test_prep_counts_the_agents_brief_and_the_fallback_prep_not_what_older_tools_wrote(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Prep Co", domain="prep.example", assigned_to_id=me)
    now = utc_now_naive()
    soon = now + timedelta(days=1)

    async def on_a_deal(title, brief_at=None, stage="demo_scheduled", notes_state="waiting", **columns):
        deal = await make_deal(db_session, account, assigned_to_id=me, stage=stage)
        meeting = await _meeting(db_session, title, scheduled_at=soon, company_id=account, deal_id=deal, created_at=now, attendees=[{"email": "buyer@prep.example"}], **columns)
        if brief_at:
            db_session.add(DealStateRecord(deal_id=deal, highlights="Who's coming.", brief_at=brief_at))
        if notes_state:
            db_session.add(MeetingStateRecord(meeting_id=meeting, deal_id=deal, scheduled_at=soon, ends_at=soon + timedelta(hours=1), is_first=True, notes_state=notes_state))
        return meeting

    written = await on_a_deal("Brief since booked", brief_at=now + timedelta(minutes=5))
    earlier = await on_a_deal("Brief from an earlier meeting", brief_at=now - timedelta(days=3))
    old = await on_a_deal("Only old tools", pre_brief="Old brief.", demo_strategy="Old story.", research_data={"executive_briefing": "Old intel."}, meeting_score=70)
    fallback = await on_a_deal("Fallback prep")
    customer = await on_a_deal("A customer's daily sync", stage="closed_won", notes_state=None)
    followed_won = await on_a_deal("Followed before the deal was won", stage="closed_won")
    repeat = await on_a_deal("A repeat of a series", notes_state="skipped")
    by_hand = await on_a_deal("Added by hand", notes_state=None)
    db_session.add(ResearchBrief(kind="meeting", meeting_id=fallback, status="ready", content={"goal": "Agree a pilot."}))
    await db_session.flush()

    body = await _list(api, me)
    assert {m["id"]: m["prep"] for m in body["items"]} == {
        str(written): {"agent_brief": True, "researched": False, "brief_due": True},
        str(earlier): {"agent_brief": False, "researched": False, "brief_due": True},
        str(old): {"agent_brief": False, "researched": False, "brief_due": True},
        str(fallback): {"agent_brief": False, "researched": True, "brief_due": True},
        str(customer): {"agent_brief": False, "researched": False, "brief_due": False},
        str(followed_won): {"agent_brief": False, "researched": False, "brief_due": False},
        str(repeat): {"agent_brief": False, "researched": False, "brief_due": False},
        str(by_hand): {"agent_brief": False, "researched": False, "brief_due": False},
    }
    assert {m["id"] for m in (await _list(api, me, prep="ready"))["items"]} == {str(written), str(fallback)}
    # "No brief yet" is only what's still owed one, the same as the tag says.
    assert {m["id"] for m in (await _list(api, me, prep="missing"))["items"]} == {str(earlier), str(old)}


async def test_a_meeting_shows_who_is_in_the_room_its_prep_its_outcome_and_the_earlier_ones(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Room Co")
    known = await make_prospect(db_session, account, first_name="Kim", last_name="Ray", title="VP Professional Services", email="kim@room.example", phone="+1 415 555 0100")
    now = utc_now_naive()
    earlier = await _meeting(db_session, "Intro", scheduled_at=now - timedelta(days=10), status="completed", company_id=account, ai_summary="Agreed to a demo.", attendees=[{"name": "Kim Ray", "email": "kim@room.example"}])
    meeting = await _meeting(
        db_session, "Room demo", scheduled_at=now - timedelta(hours=2), company_id=account, external_source="tldv",
        meeting_url="https://tldv.io/app/meetings/abc", raw_notes="They want a PoC.", meeting_score=80, next_steps="Send the scope.",
        attendees=[
            {"name": "Rep", "email": "rep@beacon.li", "role": "organizer"},
            {"name": "Kim Ray", "email": "KIM@room.example", "contact_id": str(known)},
            {"name": "Sam Lee", "email": "sam@room.example", "title": "SVP Delivery"},
        ],
        research_data={"tldv": {"action_items": [{"text": "Send the scope"}], "follow_up_email_draft": "Hi Kim"}},
    )  # fmt: skip
    await db_session.execute(
        text("UPDATE companies SET enrichment_cache = :cache WHERE id = :id"),
        {"cache": json.dumps({"icp_analysis": {"data": {"beacon_angle": "Capacity"}, "analyzed_at": "2026-10-01"}}), "id": account},
    )

    d = (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(me, "ae")))).json()

    assert [(a["name"], a["internal"], a["seniority"]) for a in d["attendees"]] == [("Kim Ray", False, "vp"), ("Sam Lee", False, "exec"), ("Rep", True, None)]
    assert d["attendees"][0]["prospect_id"] == str(known) and d["attendees"][0]["title"] == "VP Professional Services"
    assert d["attendees"][0]["phone"] == "+1 415 555 0100"
    assert d["top_seniority"] == "exec" and d["external_count"] == 2
    assert d["level"]["suggestion"]["level"] == "L3" and d["level"]["suggestion"]["confidence"] == "high"
    assert d["research"] is None and d["prep"] == {"agent_brief": False, "researched": False, "brief_due": False} and d["recording"]["follow_up_email_draft"] == "Hi Kim"
    assert d["join_url"] is None and d["recording_page"] == "https://tldv.io/app/meetings/abc" and d["has_recording"] is True
    assert d["outcome"]["notes"] == "They want a PoC." and d["outcome"]["score"] == 80 and d["outcome"]["next_steps"] == "Send the scope."
    assert [(p["id"], p["summary"]) for p in d["previous"]] == [(str(earlier), "Agreed to a demo.")]
    assert d["account_research"] == {"icp_analysis": {"beacon_angle": "Capacity"}}
    missing = await api.get(f"/api/v2/meetings/{account}", headers=bearer(token_for(me, "ae")))
    assert missing.status_code == 404


async def test_the_research_tab_reads_what_the_agents_found_and_nothing_older(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Agent Co", domain="agentco.example")
    now = utc_now_naive()
    meeting = await _meeting(db_session, "Agent demo", scheduled_at=now + timedelta(days=1), company_id=account, attendees=[{"email": "ana@agentco.example"}], research_data={"executive_briefing": "Old intel."})
    unlinked = await _meeting(db_session, "No account", scheduled_at=now + timedelta(days=1), owner_user_id=me)
    db_session.add(SourcingAccountRecord(company_name="Agent Co", domain="agentco.example", section="sales", company_id=account, motion="M1", lead_package="Implementation", is_test=False, status="backlog", research={"verdict": "Target", "icp_why": "Services heavy.", "personas": ["VP PS"], "internal_note": "not for agents"}))
    db_session.add(IntentSignalRecord(company_id=account, domain="agentco.example", source="exa", type="hiring", polarity="positive", detail="Hiring a VP of Delivery", created_at=now - timedelta(days=1)))
    db_session.add(IntentSignalRecord(company_id=account, domain="agentco.example", source="exa", type="news", polarity="positive", detail="Too long ago", created_at=now - timedelta(days=200)))
    await db_session.flush()
    headers = bearer(token_for(me, "ae"))

    body = (await api.get(f"/api/v2/meetings/{meeting}/agent-research", headers=headers)).json()

    assert body["research"] == {"verdict": "Target", "icp_why": "Services heavy."} and body["motion"] == "M1" and body["package"] == "Implementation" and body["personas"] == ["VP PS"]
    assert [signal["detail"] for signal in body["signals"]] == ["Hiring a VP of Delivery"] and body["events"] == []
    assert (await api.get(f"/api/v2/meetings/{unlinked}/agent-research", headers=headers)).json() == {"research": {}, "motion": None, "package": None, "personas": [], "signals": [], "events": []}
    assert (await api.get(f"/api/v2/meetings/{account}/agent-research", headers=headers)).status_code == 404


async def test_options_carry_the_outcome_flags_and_the_sop_guidance(api, db_session):
    me = await make_user(db_session, role="sdr")
    options = (await api.get("/api/v2/meetings/options", headers=bearer(token_for(me, "sdr")))).json()
    held = [o["value"] for o in options["outcomes"] if o["flags"].get("held")]
    assert held == ["completed"] and {o["value"] for o in options["outcomes"]} == {"completed", "no_show", "rescheduled", "cancelled"}
    assert all("Next:" in level["hint"] for level in options["call_levels"])


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Vice President, Delivery", "exec"), ("CHRO", "exec"), ("Founder & CEO", "exec"), ("VP, Implementation", "vp"),
        ("Vice President, Delivery", "vp"), ("Head of Professional Services", "vp"), ("AVP, Global Services", "director"),
        ("Senior Director, PMO", "director"), ("Program Manager", None), (None, None),
    ],
)  # fmt: skip
def test_seniority_reads_titles_like_the_sop(title, expected):
    assert seniority(title) == expected


def test_the_suggested_level_puts_seniority_before_group_size():
    assert suggest_level([{"name": "Ana", "title": "SVP Delivery"}]).level == "L3"
    group = suggest_level([{"name": "A", "title": "Director"}, {"name": "B"}])
    assert (group.level, group.confidence) == ("L2", "low")
    assert suggest_level([{"name": "C", "title": "VP Implementation"}]).model_dump()["confidence"] == "high"
    assert suggest_level([]).level is None
