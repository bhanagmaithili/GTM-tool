"""A transcript doesn't prove a meeting happened: we can talk with nobody else there. Someone from their side has to have joined."""
from __future__ import annotations

import base64
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.clients.gmail_inbox import _doc_link
from gtm.modules.dealcycle import notes as cycle_notes
from gtm.modules.meetings import attendance, notetaker
from gtm.modules.meetings.autoheld import mark_held
from gtm.modules.meetings.schemas import Speaker
from gtm.platform import ai
from gtm.platform.types import utc_now_naive
from tests.gtm.deal_cycle_helpers import FakeWorkspace
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_user, token_for
from tests.gtm.test_gtm_deal_cycle import NOW, held_meeting, run_of, scene


@pytest.fixture(autouse=True)
async def rule_already_shipped(db_session):
    """These meetings are all from after the rule shipped, unless a test says otherwise."""
    await db_session.execute(text("UPDATE workspace_settings SET meetings_judged_from = '2020-01-01' WHERE id = 1"))


def said(*speakers: str) -> str:
    return json.dumps({"tldv": {"transcript": {"data": [{"speaker": name, "startTime": index * 30, "endTime": index * 30 + 20, "text": "Words."} for index, name in enumerate(speakers)]}}})


def person(name: str, internal: bool | None) -> Speaker:
    return Speaker(name=name, internal=internal, prospect_id=None, seconds=30, share=0.5)


@pytest.mark.parametrize(
    ("speakers", "joined"),
    [
        ([person("Ada", True), person("Kim", False)], "yes"),
        ([person("Ada", True), person("Someone not on the invite", None)], "yes"),  # the CRM can't tell more, so they count as theirs
        ([person("Ada", True), person("Sam", True)], "no"),
    ],
)
def test_who_spoke_decides(speakers, joined):
    assert attendance.from_speakers(speakers).joined == joined


def test_no_speakers_says_nothing():
    assert attendance.from_speakers([]) is None


class FakeAi:
    """Claude's messages.create, answering as told and keeping what it was asked."""

    def __init__(self, joined="yes", evidence="Kim asked about pricing."):
        self.calls: list[dict] = []
        self.joined, self.evidence = joined, evidence
        self.messages = self

    async def create(self, **request):
        self.calls.append(request)
        usage = SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input={"joined": self.joined, "evidence": self.evidence})], usage=usage)


async def _rep_and_account(db_session):
    rep = await make_user(db_session, role="ae", name="Ada Rep", email="ada@beacon.li")
    account = await make_account(db_session, name="Vistex", domain="vistex.example", assigned_to_id=rep)
    return rep, account


async def _meeting(db_session, account, at, **columns):
    values = {"title": "Vistex and Beacon", "company_id": account, "scheduled_at": at, "status": "scheduled", "external_source": "google_calendar", "attendees": [{"name": "Kim Ray", "email": "kim@vistex.example"}, {"name": "Ada Rep", "email": "ada@beacon.li"}], "manually_linked": False, **columns}
    return await insert_row(db_session, "meetings", **values)


async def _recording(db_session, account, at, *speakers, **columns):
    values = {"title": "Vistex recording", "status": "completed", "external_source": "tldv", "research_data": said(*speakers), **columns}
    return await _meeting(db_session, account, at + timedelta(minutes=2), **values)


async def _note(db_session, meeting, rep, *, body="Kim asked about pricing and agreed a pilot.", subject="Notes", **columns):
    return await insert_row(db_session, "meeting_notes", meeting_id=meeting, user_id=rep, provider="gemini", message_id=str(uuid.uuid4()), subject=subject, sender="gemini-notes@google.com", received_at=utc_now_naive(), text=body, **columns)


async def _status(db_session, meeting):
    row = (await db_session.execute(text("SELECT status, outcome_source FROM meetings WHERE id = :id"), {"id": meeting})).first()
    return tuple(row)


async def test_a_recording_with_only_our_people_is_a_no_show_however_it_was_marked(db_session):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    at = now - timedelta(days=1)
    only_ours = await _meeting(db_session, account, at)
    await _recording(db_session, account, at, "Ada Rep")
    joined = await _meeting(db_session, account, now - timedelta(days=2))
    await _recording(db_session, account, now - timedelta(days=2), "Ada Rep", "Kim Ray")
    unknown = await _meeting(db_session, account, now - timedelta(days=3))
    await _recording(db_session, account, now - timedelta(days=3), "Ada Rep", "Someone Else")

    marked = await mark_held(db_session, now)

    assert marked == {"recording": 2, "no_client": 1}
    assert await _status(db_session, only_ours) == ("no_show", "no_client")
    assert await _status(db_session, joined) == ("completed", "recording")
    assert await _status(db_session, unknown) == ("completed", "recording")


async def test_only_our_people_outranks_a_follow_up_email_and_a_reps_word_outranks_it_all(db_session):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    at = now - timedelta(days=1)
    meeting = await _meeting(db_session, account, at, title="Vistex pricing")
    await _recording(db_session, account, at, "Ada Rep")
    await add_activity(db_session, type="email", source="personal_email_sync", email_from="Ada <ada@beacon.li>", email_to="kim@vistex.example", email_subject="Vistex pricing recap", created_at=at + timedelta(hours=3))
    logged = await _meeting(db_session, account, now - timedelta(days=2), status="completed", outcome_source="manual")
    await _recording(db_session, account, now - timedelta(days=2), "Ada Rep")
    cleared = await _meeting(db_session, account, now - timedelta(days=3), outcome_source="manual")
    await _recording(db_session, account, now - timedelta(days=3), "Ada Rep")

    await mark_held(db_session, now)

    assert await _status(db_session, meeting) == ("no_show", "no_client")
    assert await _status(db_session, logged) == ("completed", "manual")
    assert await _status(db_session, cleared) == ("scheduled", "manual")


async def test_notes_are_read_once_and_only_a_yes_makes_it_held(db_session, monkeypatch):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    client = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    yes = await _meeting(db_session, account, now - timedelta(days=1))
    await _note(db_session, yes, rep)

    assert await mark_held(db_session, now) == {"notes": 1}
    assert await _status(db_session, yes) == ("completed", "notes")
    prompt = client.calls[0]["messages"][0]["content"]
    assert "Kim Ray" in prompt and "Ada Rep" in prompt and "agreed a pilot" in prompt
    await db_session.execute(text("UPDATE meetings SET status = 'scheduled', outcome_source = NULL WHERE id = :id"), {"id": yes})
    await mark_held(db_session, now)
    assert len(client.calls) == 1  # what it said stays on the note
    await db_session.flush()
    assert (await db_session.execute(text("SELECT count(*) FROM ai_calls WHERE feature = 'meetings.attendance'"))).scalar() == 1


@pytest.mark.parametrize("answer", ["no", "unsure"])
async def test_notes_that_dont_show_them_are_left_for_the_rep_and_say_why(api, db_session, monkeypatch, answer):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi(answer, "Only Ada presented."))
    meeting = await _meeting(db_session, account, now - timedelta(days=1), title="Vistex pricing")
    await _note(db_session, meeting, rep)
    if answer == "no":  # a follow-up doesn't overrule them
        await add_activity(db_session, type="email", source="personal_email_sync", email_from="Ada <ada@beacon.li>", email_to="kim@vistex.example", email_subject="Vistex pricing recap", created_at=now - timedelta(hours=20))

    assert await mark_held(db_session, now) == {}
    assert await _status(db_session, meeting) == ("scheduled", None)
    page = (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(rep, "ae")))).json()
    assert ("Only Ada presented." in page["client_check"]) if answer == "no" else ("don't show whether" in page["client_check"])


async def test_with_no_ai_nothing_is_decided_and_opening_the_page_runs_none(api, db_session, monkeypatch):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    monkeypatch.setattr(ai, "claude_client", lambda: None)
    meeting = await _meeting(db_session, account, now - timedelta(days=1))
    await _note(db_session, meeting, rep)
    assert await mark_held(db_session, now) == {}
    client = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    page = (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(rep, "ae")))).json()
    # Nothing's been read, so it doesn't claim the notes said anything.
    assert page["status"] == "scheduled" and page["client_check"] is None and client.calls == []


async def test_when_this_ships_nothing_changes_on_meetings_from_before_it(db_session, monkeypatch):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    client = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    at = now - timedelta(days=2)
    only_ours = await _meeting(db_session, account, at, title="Vistex pricing")
    await _recording(db_session, account, at, "Ada Rep")
    await add_activity(db_session, type="email", source="personal_email_sync", email_from="Ada <ada@beacon.li>", email_to="kim@vistex.example", email_subject="Vistex pricing recap", created_at=at + timedelta(hours=3))
    noted = await _meeting(db_session, account, now - timedelta(days=4))
    await _note(db_session, noted, rep)
    spoke = await _meeting(db_session, account, now - timedelta(days=6))
    await _recording(db_session, account, now - timedelta(days=6), "Ada Rep", "Kim Ray")
    await db_session.execute(text("UPDATE workspace_settings SET meetings_judged_from = :at WHERE id = 1"), {"at": now - timedelta(hours=1)})

    marked = await mark_held(db_session, now)

    assert marked == {"recording": 1}  # as it always has
    assert await _status(db_session, spoke) == ("completed", "recording")
    assert await _status(db_session, only_ours) == ("scheduled", None)  # not a no-show, and not held on the strength of an email either
    assert await _status(db_session, noted) == ("scheduled", None) and client.calls == []


async def test_a_run_reads_only_so_many_notes(db_session, monkeypatch):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    client = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    monkeypatch.setattr("gtm.modules.meetings.autoheld.NOTES_READ_PER_RUN", 2)
    for days in range(1, 6):
        await _note(db_session, await _meeting(db_session, account, now - timedelta(days=days)), rep)
    marked = await mark_held(db_session, now)
    assert len(client.calls) == 2 and marked == {"notes": 2}


async def test_a_note_placed_by_time_that_names_another_meeting_doesnt_show_or_count(api, db_session, monkeypatch):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    client = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    meeting = await _meeting(db_session, account, now - timedelta(days=1), title="Vistex Daily Cadence")
    await _note(db_session, meeting, rep, subject="Notes: 'Westbridge x Beacon' 1 Sept 2026", matched_by="time")
    await _note(db_session, meeting, rep, subject="Notes: 'BillTrust - Internal Daily Sync' 1 Sept 2026", matched_by="time", body="Another call, one word in common.")
    await _note(db_session, meeting, rep, subject="Meeting on 28 Aug 2026 at 5:12 PM IST", matched_by="time", body="Kim said yes.")
    await _note(db_session, meeting, rep, subject="Notes: 'Vistex Daily Cadence' 1 Sept 2026", matched_by="time", body="Ours, by name.")

    page = (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(rep, "ae")))).json()
    assert sorted(note["text"] for note in page["notetaker_notes"]) == ["Kim said yes.", "Ours, by name."]
    # Still on record.
    assert (await db_session.execute(text("SELECT count(*) FROM meeting_notes WHERE meeting_id = :id"), {"id": meeting})).scalar() == 4


def test_a_note_needs_as_much_of_a_meetings_name_to_stay_as_it_needs_to_be_placed():
    title = "Darwinbox Daily Cadence"
    assert notetaker.names_another("Notes: 'BillTrust - Internal Daily Sync' 1 Sept 2026", "time", title)
    assert not notetaker.names_another("Notes: 'Darwinbox Daily' 1 Sept 2026", "time", title)
    assert not notetaker.names_another("Notes: 'BillTrust - Internal Daily Sync' 1 Sept 2026", "title", title)
    assert not notetaker.names_another("Meeting on 28 Aug 2026 at 5:12 PM IST", "time", title)


def test_a_note_naming_a_meeting_is_never_placed_by_when_it_arrived():
    at = utc_now_naive()
    only_one = [SimpleNamespace(id=uuid.uuid4(), title="Vistex Daily Cadence", scheduled_at=at - timedelta(minutes=30), meeting_url=None)]
    assert notetaker.best_meeting(only_one, "Notes: 'Westbridge x Beacon' 1 Sept 2026", "Words.", at) == (None, None)
    assert notetaker.best_meeting(only_one, '"Billtrust x Beacon : Ironclad closure" meeting notes and AI answers are ready', "Words.", at) == (None, None)
    assert notetaker.best_meeting(only_one, "Meeting on 28 Aug 2026 at 5:12 PM IST", "Words.", at) == (only_one[0].id, "time")
    assert notetaker.best_meeting(only_one, "Notes: 'Vistex Daily Cadence' 1 Sept 2026", "Words.", at) == (only_one[0].id, "title")


def test_tldvs_wording_isnt_taken_for_part_of_the_title():
    assert notetaker.title_of('"Billtrust x Beacon : Ironclad closure" meeting notes and AI answers are ready ✅') == "Billtrust x Beacon : Ironclad closure"


async def test_a_note_finds_a_teammates_meeting_by_name_when_the_mailbox_owner_has_none(db_session):
    rep, account = await _rep_and_account(db_session)
    other = await make_user(db_session, role="ae", email="sam@beacon.li")
    at = utc_now_naive() - timedelta(minutes=20)
    await _meeting(db_session, account, at, title="Vistex Daily Cadence", owner_user_id=rep)
    theirs = await _meeting(db_session, account, at, title="Westbridge x Beacon", owner_user_id=other, attendees=[{"email": "pat@westbridge.example"}])
    await notetaker.capture(db_session, user_id=rep, mailbox="ada@beacon.li", message_id="<g1@google.com>", sender="gemini-notes@google.com", subject="Notes: 'Westbridge x Beacon' 2 Nov 2026", text="Pat asked about pricing.")
    row = (await db_session.execute(text("SELECT meeting_id, matched_by FROM meeting_notes WHERE message_id = '<g1@google.com>'"))).first()
    assert (row.meeting_id, row.matched_by) == (theirs, "title")


def test_gemini_keeps_its_doc_link_in_the_html_part():
    def part(mime, body):
        return {"mimeType": mime, "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()}}

    html = '<a href="https://docs.google.com/document/d/abc_123-x/edit?usp=meet">Open meeting notes</a>'
    assert _doc_link({"mimeType": "multipart/alternative", "parts": [part("text/plain", "Open meeting notes"), part("text/html", html)]}) == "https://docs.google.com/document/d/abc_123-x"
    wrapped = "https://www.google.com/url?q=https%3A%2F%2Fdocs.google.com%2Fdocument%2Fd%2Fwrapped1%2Fedit"
    assert _doc_link(part("text/html", f'<a href="{wrapped}">Open</a>')) == "https://docs.google.com/document/d/wrapped1"
    assert _doc_link(part("text/plain", "No link here")) == ""


async def test_the_deal_cycle_takes_notes_only_when_they_show_someone_from_their_side(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await insert_row(db_session, "meeting_notes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com", received_at=NOW, text="Only Ada presented.", client_joined="no", client_joined_why="Only Ada presented.")

    result = await cycle_notes.check(db_session, FakeWorkspace(), NOW)

    assert result["notes_found"] == 0 and state.notes_state != "found"
    assert deal.stage == "demo_scheduled" and await run_of(db_session, "meeting_ended") is None  # no stage move and no follow-up
    told = (await db_session.execute(text("SELECT title, body FROM notifications WHERE user_id = :id"), {"id": ae.user_id})).first()
    assert told.title.startswith("Did ") and "Only Ada presented." in told.body


async def test_the_deal_cycle_takes_a_recording_only_when_someone_from_their_side_spoke(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal, attendees=[{"email": "dana@acme.example", "name": "Dana Lee"}])
    await insert_row(db_session, "meetings", title="tl;dv copy", deal_id=deal.id, company_id=deal.company_id, scheduled_at=state.scheduled_at, status="no_show", external_source="tldv", external_source_id="t1", raw_notes="We waited.", research_data=said("Ada Rep"), attendees=[{"email": "dana@acme.example"}], manually_linked=False, created_at=NOW, updated_at=NOW)
    await make_user(db_session, role="ae", name="Ada Rep", email="ada.rep@beacon.li")

    result = await cycle_notes.check(db_session, FakeWorkspace(), NOW)

    assert result["notes_found"] == 0 and deal.stage == "demo_scheduled" and meeting_id is not None


async def test_logging_it_held_is_the_reps_word_for_the_notes(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal, status="completed")
    await insert_row(db_session, "meeting_notes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com", received_at=NOW, text="Only Ada presented.", client_joined="no")

    assert (await cycle_notes.check(db_session, FakeWorkspace(), NOW))["notes_found"] == 1
    assert state.notes_state == "found" and deal.stage == "demo_done"


async def test_old_recordings_are_rechecked_only_when_asked_and_what_a_rep_logged_stays(db_session):
    rep, account = await _rep_and_account(db_session)
    now = utc_now_naive()
    old = now - timedelta(days=60)
    booked = await _meeting(db_session, account, old)
    recorded = await _recording(db_session, account, old, "Ada Rep")
    spoke = await _recording(db_session, account, now - timedelta(days=61), "Kim Ray")
    logged = await _recording(db_session, account, now - timedelta(days=62), "Ada Rep", outcome_source="manual")

    lines = await attendance.recheck_recordings(db_session, apply=False, now=now)
    assert len(lines) == 1 and "2 rows" in lines[0]
    assert await _status(db_session, recorded) == ("completed", None)  # a dry run changes nothing

    await attendance.recheck_recordings(db_session, apply=True, now=now)
    assert await _status(db_session, recorded) == ("no_show", "no_client") and await _status(db_session, booked) == ("no_show", "no_client")
    assert await _status(db_session, spoke) == ("completed", None) and await _status(db_session, logged) == ("completed", "manual")
    assert await attendance.recheck_recordings(db_session, apply=False, now=now) == []


async def test_the_sync_only_marks_a_recording_held_when_someone_from_their_side_spoke(db_session):
    await _rep_and_account(db_session)
    transcript = lambda *names: {"data": [{"speaker": name, "startTime": 0, "endTime": 20} for name in names]}  # noqa: E731
    invite = [{"name": "Kim Ray", "email": "kim@vistex.example"}, {"name": "Ada Rep", "email": "ada@beacon.li"}]
    status = lambda names, **kw: attendance.status_of_recording(db_session, attendees=invite, transcript=transcript(*names), **{"has_text": True, "internal_meeting": False, **kw})  # noqa: E731
    assert await status(["Ada Rep", "Kim Ray"]) == ("completed", None)
    assert await status(["Ada Rep"]) == ("no_show", "no_client")
    assert await status([]) == ("scheduled", None)  # no speakers: for the rep
    assert await status(["Ada Rep"], has_text=False) == ("scheduled", None)
    assert await status(["Ada Rep"], internal_meeting=True) == ("completed", None)
