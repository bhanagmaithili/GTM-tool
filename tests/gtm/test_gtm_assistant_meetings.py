"""Finding a meeting by name and reading it, the questions that failed every time on 1 Nov (spec 39.1, 39.4, 39.15 questions 5 and 6)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.assistant import toolkit
from gtm.modules.assistant.chat import TOOLS
from gtm.modules.assistant.meeting_reads import transcript_lines, transcript_parts
from gtm.modules.assistant.toolkit import ToolContext
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_deal, make_user


def _ctx(session, rep, tz="UTC") -> ToolContext:
    return ToolContext(session=session, actor=Actor(user_id=rep, email="rep@beacon.test", name="Rep", role="ae"), tz=tz, thread_id=uuid.uuid4())


async def _use(ctx: ToolContext, tool: str, **tool_input):
    result, is_error, _ = await toolkit.run(TOOLS, tool, tool_input, ctx)
    assert not is_error, result
    return json.loads(result)


async def _meeting(session, title, at, **columns):
    values = {
        "status": "scheduled", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": utc_now_naive(), "updated_at": utc_now_naive(),
        "external_source": "google_calendar", "attendees": [{"email": "mark@zellis.com", "name": "Mark Redley"}], **columns,
    }  # fmt: skip
    return await insert_row(session, "meetings", title=title, scheduled_at=at, **values)


def _titles(found) -> list[str]:
    return [m["title"] for m in found.get("meetings", [])]


async def test_my_last_meeting_with_a_company_finds_the_newest_that_took_place(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    deal = await make_deal(db_session, zellis, name="Zellis Services Automation", assigned_to_id=rep)
    now = utc_now_naive()
    await _meeting(db_session, "Older demo", now - timedelta(days=30), company_id=zellis, deal_id=deal, status="completed")
    await _meeting(db_session, "ROI review", now - timedelta(days=3), company_id=zellis, deal_id=deal, status="completed", raw_notes="They want payroll first.")
    await _meeting(db_session, "No-show follow up", now - timedelta(days=1), company_id=zellis, deal_id=deal, status="no_show")
    await _meeting(db_session, "Moved", now - timedelta(hours=5), company_id=zellis, deal_id=deal, status="rescheduled")
    await _meeting(db_session, "Next week's call", now + timedelta(days=7), company_id=zellis, deal_id=deal)

    found = await _use(_ctx(db_session, rep), "find_meetings", company="zellis", when="last", held_only=True, mine=True)

    assert _titles(found)[:2] == ["ROI review", "Older demo"]
    top = found["meetings"][0]
    assert top["has_notes"] is True and top["has_recording"] is False and top["their_side"] == ["Mark Redley"] and top["status"] == "completed"
    assert top["deal"]["name"] == "Zellis Services Automation" and top["url"].startswith("/meetings/")


async def test_the_next_meeting_is_the_soonest_still_open(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    now = utc_now_naive()
    await _meeting(db_session, "Later", now + timedelta(days=9), company_id=zellis)
    await _meeting(db_session, "Sooner", now + timedelta(days=2), company_id=zellis)
    await _meeting(db_session, "Done", now - timedelta(days=2), company_id=zellis, status="completed")

    assert _titles(await _use(_ctx(db_session, rep), "find_meetings", company="Zellis", when="next")) == ["Sooner", "Later"]


async def test_a_name_finds_it_however_it_is_written_and_by_an_old_merged_name(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    cornerstone = await make_account(db_session, name="Cornerstone OnDemand", domain="cornerstoneondemand.com")
    await make_account(db_session, name="CSOD", domain="csod.unknown", merged_into_id=cornerstone)
    day_force = await make_account(db_session, name="Day-Force, Inc.", domain="dayforce.example")
    now = utc_now_naive()
    await _meeting(db_session, "Discovery", now - timedelta(days=2), company_id=cornerstone, attendees=[{"email": "a@cornerstoneondemand.com"}])
    await _meeting(db_session, "Intro", now - timedelta(days=2), company_id=day_force, attendees=[{"email": "b@dayforce.example"}])
    ctx = _ctx(db_session, rep)

    assert _titles(await _use(ctx, "find_meetings", company="CSOD")) == ["Discovery"]
    assert _titles(await _use(ctx, "find_meetings", company="dayforce inc")) == ["Intro"]
    named = await _use(ctx, "find_records", query="CSOD", types=["account"])
    assert "Cornerstone OnDemand" in [a["name"] for a in named["accounts"]]


async def test_an_invite_nobody_linked_is_found_by_the_companys_domain_or_title(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    await make_account(db_session, name="Zellis", domain="zellis.com")
    now = utc_now_naive()
    # Nobody linked these, so they're the rep's own calendar's: the rep is on each.
    await _meeting(db_session, "Catch up", now - timedelta(days=1), attendees=[{"email": "mark@zellis.com"}, {"email": "rep@beacon.test"}])
    await _meeting(db_session, "Zellis workshop", now - timedelta(days=2), attendees=[{"email": "someone@other.example"}, {"email": "rep@beacon.test"}])
    await _meeting(db_session, "Something else", now - timedelta(days=3), attendees=[{"email": "someone@other.example"}, {"email": "rep@beacon.test"}])

    assert _titles(await _use(_ctx(db_session, rep), "find_meetings", company="Zellis")) == ["Catch up", "Zellis workshop"]


async def test_someone_from_a_company_on_another_accounts_meeting_is_not_a_meeting_with_that_company(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    await make_account(db_session, name="Zellis", domain="zellis.com")
    benifex = await make_account(db_session, name="Benifex", domain="benifex.example")
    await _meeting(db_session, "Platform demo", utc_now_naive() - timedelta(days=1), company_id=benifex, attendees=[{"email": "mark@zellis.com"}, {"email": "a@benifex.example"}])

    assert _titles(await _use(_ctx(db_session, rep), "find_meetings", company="Zellis")) == []


async def test_a_past_meeting_with_nothing_logged_says_so(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    await _meeting(db_session, "Follow up", utc_now_naive() - timedelta(days=1), company_id=zellis)

    assert (await _use(_ctx(db_session, rep), "find_meetings", company="Zellis"))["meetings"][0]["status"] == "no outcome logged"


async def test_earlier_meetings_are_only_the_earlier_ones(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    now = utc_now_naive()
    meeting = await _meeting(db_session, "This one", now - timedelta(days=5), company_id=zellis, status="completed")
    await _meeting(db_session, "Before it", now - timedelta(days=9), company_id=zellis, status="completed")
    for later in range(8):
        await _meeting(db_session, f"After it {later}", now + timedelta(days=9 + later), company_id=zellis)

    read = await _use(_ctx(db_session, rep), "get_meeting", meeting_id=str(meeting))

    assert [row["title"] for row in read["earlier"]] == ["Before it"]


async def test_with_the_transcript_asked_for_it_is_not_pushed_out_by_the_highlights(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    data = {"tldv": {"highlights": {"data": [{"text": "x" * 600}] * 25}, "action_items": ["Send it"], "transcript": {"data": [{"speaker": "Mark", "text": "We  want   payroll."}]}}}
    meeting = await _meeting(db_session, "Recorded", utc_now_naive() - timedelta(days=1), external_source="tldv", research_data=data, attendees=[{"email": "mark@zellis.com"}, {"email": "rep@beacon.test"}])

    read = await _use(_ctx(db_session, rep), "get_meeting", meeting_id=str(meeting), include_transcript=True)

    assert "highlights" not in read["recording"] and read["recording"]["action_items"] == ["Send it"]
    assert read["transcript"]["text"] == "Mark: We want payroll."


async def test_by_person_and_by_deal(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    deal = await make_deal(db_session, zellis, name="Payroll Automation")
    now = utc_now_naive()
    await _meeting(db_session, "With Mark", now - timedelta(days=1), company_id=zellis, deal_id=deal)
    await _meeting(db_session, "With Alison", now - timedelta(days=2), company_id=zellis, attendees=[{"email": "alison.bartlett@zellis.com", "name": "Alison Bartlett"}])
    ctx = _ctx(db_session, rep)

    assert _titles(await _use(ctx, "find_meetings", person="Mark Redley")) == ["With Mark"]
    assert _titles(await _use(ctx, "find_meetings", person="alison.bartlett@zellis.com")) == ["With Alison"]
    assert _titles(await _use(ctx, "find_meetings", deal="payroll automation")) == ["With Mark"]


async def test_mine_falls_back_to_the_team_when_a_named_meeting_is_someone_elses(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    other = await make_user(db_session, email="other@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com", assigned_to_id=other)
    await _meeting(db_session, "Their call", utc_now_naive() - timedelta(days=1), company_id=zellis)

    found = await _use(_ctx(db_session, rep), "find_meetings", company="Zellis", mine=True)

    assert _titles(found) == ["Their call"] and "team" in found["note"]


async def test_my_meetings_from_last_week_follow_the_page_in_my_time_zone(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com", assigned_to_id=rep)
    other = await make_account(db_session, name="Acme", domain="acme.example")
    # 02:00 UTC on Mon 26 Oct is still Sunday 25 Oct in Los Angeles, the week before.
    await _meeting(db_session, "Sunday evening, there", _at(2026, 10, 26, 2), company_id=zellis)
    await _meeting(db_session, "Tuesday", _at(2026, 10, 27, 15), company_id=zellis)
    await _meeting(db_session, "Internal", _at(2026, 10, 27, 16), company_id=zellis, is_internal=True)
    await _meeting(db_session, "Someone else's", _at(2026, 10, 28, 15), company_id=other)
    await _meeting(db_session, "Next week", _at(2026, 11, 2, 15), company_id=zellis)

    found = await _use(_ctx(db_session, rep, "America/Los_Angeles"), "find_meetings", when="range", since="2026-10-26", until="2026-11-01", mine=True)

    assert _titles(found) == ["Tuesday"]
    assert found["meetings"][0]["at"] == "Tue 27 Oct 2026, 08:00"


def _at(year, month, day, hour):
    return utc_now_naive().replace(year=year, month=month, day=day, hour=hour, minute=0, second=0, microsecond=0)


async def test_a_customers_call_is_found_by_name_and_says_what_it_is(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    customer = await make_account(db_session, name="Deputy", domain="deputy.example")
    won_at = utc_now_naive() - timedelta(days=60)
    await make_deal(db_session, customer, name="Deputy Won", stage="closed_won", stage_entered_at=won_at)
    await _meeting(db_session, "Weekly delivery sync", utc_now_naive() - timedelta(days=2), company_id=customer, external_source_id="abc123_20261020T150000Z", attendees=[{"email": "x@deputy.example"}])

    found = await _use(_ctx(db_session, rep), "find_meetings", company="Deputy")

    assert _titles(found) == ["Weekly delivery sync"]
    assert found["meetings"][0]["not_a_sales_meeting"] == "customer"


async def test_a_call_with_two_rows_comes_back_once_knowing_what_either_holds(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    at = utc_now_naive() - timedelta(days=1)
    tldv = {"tldv": {"transcript": {"data": [{"speaker": "Mark", "text": "We want payroll first.", "startTime": 0, "endTime": 5}]}}}
    await _meeting(db_session, "Zellis demo", at, company_id=zellis)
    await _meeting(db_session, "Zellis demo recording", at + timedelta(minutes=2), company_id=zellis, external_source="tldv", research_data=tldv)
    ctx = _ctx(db_session, rep)

    found = await _use(ctx, "find_meetings", company="Zellis")

    assert _titles(found) == ["Zellis demo"]
    assert found["meetings"][0]["has_transcript"] is True and found["meetings"][0]["has_recording"] is True


async def test_a_recording_the_name_cannot_reach_still_counts_for_the_calendar_meeting(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    at = utc_now_naive() - timedelta(days=1)
    people = [{"email": "mark@zellis.co.uk"}, {"email": "rep@beacon.test"}]
    await _meeting(db_session, "Quarterly demo", at, company_id=zellis, attendees=people)
    await _meeting(db_session, "Untitled recording", at + timedelta(minutes=2), external_source="tldv", attendees=people, research_data={"tldv": {"transcript": {"data": [{"speaker": "Mark", "text": "Hello"}]}, "notes": {"markdownContent": "Payroll first."}}})

    found = await _use(_ctx(db_session, rep), "find_meetings", company="Zellis")

    assert _titles(found) == ["Quarterly demo"]
    top = found["meetings"][0]
    assert top["has_recording"] is True and top["has_transcript"] is True and top["has_notes"] is True


async def test_nothing_found_says_what_was_searched(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")

    found = await _use(_ctx(db_session, rep), "find_meetings", company="Nobody At All")

    assert found["count"] == 0 and "No meetings matched" in found["note"]


async def test_reading_a_meeting_brings_notes_whole_with_commitments(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    deal = await make_deal(db_session, zellis, name="Zellis Services Automation")
    meeting = await _meeting(db_session, "ROI review", utc_now_naive() - timedelta(days=3), company_id=zellis, deal_id=deal, status="completed", raw_notes="Payroll first. " * 200)
    await db_session.execute(
        text("INSERT INTO deal_commitment (id, deal_id, owner_side, text, source, status) VALUES (:id, :deal, 'beacon', 'Send the ROI model by Friday', :source, 'open')"),
        {"id": uuid.uuid4(), "deal": deal, "source": f"meeting:{meeting}"},
    )

    read = await _use(_ctx(db_session, rep), "get_meeting", meeting_id=str(meeting))

    assert read["commitments"] == [{"side": "beacon", "text": "Send the ROI model by Friday", "status": "open"}]
    assert read["outcome"]["notes"].startswith("Payroll first.") and len(read["outcome"]["notes"]) > 2000  # past the usual clip
    assert read["attendees"][0]["name"] == "Mark Redley" and read["deal"]["name"] == "Zellis Services Automation"


async def test_reading_a_recording_gives_its_transcript_only_when_asked(db_session):
    rep = await make_user(db_session, email="rep@beacon.test")
    data = {"tldv": {"transcript": {"data": [{"speaker": "Mark", "text": "We want payroll first.", "startTime": 0, "endTime": 5}]}}}
    meeting = await _meeting(db_session, "Recorded", utc_now_naive() - timedelta(days=1), external_source="tldv", research_data=data, attendees=[{"email": "mark@zellis.com"}, {"email": "rep@beacon.test"}])
    ctx = _ctx(db_session, rep)

    assert (await _use(ctx, "get_meeting", meeting_id=str(meeting)))["transcript"] == "available"
    asked = await _use(ctx, "get_meeting", meeting_id=str(meeting), include_transcript=True)
    assert asked["transcript"]["text"] == "Mark: We want payroll first."


def test_a_long_transcript_comes_back_as_the_parts_that_match():
    lines = [f"Mark: Filler line number {n} about nothing much at all, going on a while." for n in range(600)]
    lines[300] = "Alison: Exceptions per pay run are about forty."
    lines[500] = "Mark: The payroll exceptions team is six people."

    parts = transcript_parts(lines, "how many exceptions per pay run", size=2000)

    assert "forty" in parts["text"] and "six people" in parts["text"] and "number 299" in parts["text"]
    assert "number 10 " not in parts["text"] and "…" in parts["text"] and "match" in parts["cut"]
    assert len(parts["text"]) <= 2100


def test_a_long_transcript_with_no_question_says_it_is_only_the_start():
    parts = transcript_parts(["Mark: words. " * 40] * 100, None, size=1000)
    assert parts["text"].startswith("Mark:") and "start" in parts["cut"]


def test_a_short_transcript_comes_back_whole_and_odd_shapes_do_not_break_it():
    assert transcript_parts(["Mark: Hi"], "anything") == {"text": "Mark: Hi"}
    assert transcript_lines({"data": [{"speaker": None, "text": " Hello "}, {"text": ""}, "junk"]}) == ["Someone: Hello"]
    assert transcript_lines("Line one\n\nLine two") == ["Line one", "Line two"]
