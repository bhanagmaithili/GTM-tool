"""A change on a calendar invite that our side made is the rep's move (P0, 4 Nov: Pravalika accepting OneTrust's proposed time)."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from app.clients.google_calendar import CalendarEvent, _parse_event
from app.services.calendar_sync import note_our_move

NOW = datetime(2026, 11, 4, 12, 0)
CHANGED = datetime(2026, 11, 4, 9, 30)


def _event(organizer: str, responses: dict[str, str]) -> CalendarEvent:
    return CalendarEvent(event_id="e1", title="Demo", start_dt=NOW, end_dt=None, organizer_email=organizer, responses=responses, updated_at=CHANGED)


def _meeting(we_accepted: bool = False) -> SimpleNamespace:
    return SimpleNamespace(we_accepted=we_accepted, rep_moved_at=None)


def test_a_meeting_we_organise_counts_when_it_is_set_or_moved_not_on_every_sync():
    ours = _event("pravalika@beacon.li", {"ana@onetrust.example": "accepted"})
    for new, moved in ((True, False), (False, True)):  # scheduled, or moved (accepting their proposed time moves it)
        meeting = _meeting()
        assert note_our_move(meeting, ours, new=new, time_changed=moved, now=NOW) and meeting.rep_moved_at == CHANGED
    still = _meeting()
    assert not note_our_move(still, ours, new=False, time_changed=False, now=NOW) and still.rep_moved_at is None


def test_accepting_their_invite_counts_once_and_again_after_they_move_it():
    theirs = _event("ana@onetrust.example", {"pravalika@beacon.li": "accepted"})
    meeting = _meeting()
    assert note_our_move(meeting, theirs, new=False, time_changed=False, now=NOW) and meeting.we_accepted
    meeting.rep_moved_at = None
    assert not note_our_move(meeting, theirs, new=False, time_changed=False, now=NOW) and meeting.rep_moved_at is None  # already accepted
    # They move it: Google asks us again, and accepting the new time is a new move.
    asked = _event("ana@onetrust.example", {"pravalika@beacon.li": "needsAction"})
    assert not note_our_move(meeting, asked, new=False, time_changed=True, now=NOW) and not meeting.we_accepted
    assert note_our_move(meeting, theirs, new=False, time_changed=False, now=NOW) and meeting.rep_moved_at == CHANGED


def test_their_own_answers_are_not_our_move_and_google_s_change_time_is_read():
    meeting = _meeting()
    assert not note_our_move(meeting, _event("ana@onetrust.example", {"ana@onetrust.example": "accepted"}), new=True, time_changed=False, now=NOW)
    raw = {"id": "e1", "summary": "Demo", "start": {"dateTime": "2026-11-05T10:00:00+05:30"}, "updated": "2026-11-04T09:30:00.000Z"}
    assert _parse_event(raw).updated_at == CHANGED
