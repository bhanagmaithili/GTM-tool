"""Google Calendar cancellations and declines reach the CRM.

Before: cancelled events and events the user declined were dropped in
_parse_event before the sync ever saw them, so the matching meeting stayed
"scheduled" — the pre-meeting brief was still generated, paid for and sent,
and meeting analytics still counted it.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.clients import google_calendar
from app.clients.google_calendar import CalendarEvent, _parse_event
from app.services import calendar_sync

CONFIRMED = {
    "id": "e1",
    "status": "confirmed",
    "summary": "Acme <> Beacon demo",
    "start": {"dateTime": "2026-11-02T10:00:00+00:00"},
    "end": {"dateTime": "2026-11-02T11:00:00+00:00"},
    "attendees": [
        {"email": "rep@beacon.li", "self": True, "responseStatus": "accepted"},
        {"email": "buyer@acme.com", "responseStatus": "accepted"},
    ],
}


def test_cancelled_event_is_dropped_by_default():
    assert _parse_event({"id": "e1", "status": "cancelled"}) is None


def test_cancelled_event_is_kept_when_asked_even_with_only_an_id():
    event = _parse_event({"id": "e1", "status": "cancelled"}, keep_inactive=True)
    assert event.status == "cancelled"
    assert event.is_inactive is True


def test_declined_event_is_kept_and_marked_when_asked():
    raw = {**CONFIRMED, "attendees": [
        {"email": "rep@beacon.li", "self": True, "responseStatus": "declined"},
        {"email": "buyer@acme.com", "responseStatus": "accepted"},
    ]}
    assert _parse_event(raw) is None
    event = _parse_event(raw, keep_inactive=True)
    assert event.self_declined is True
    assert event.is_inactive is True


def test_confirmed_event_is_active():
    event = _parse_event(CONFIRMED, keep_inactive=True)
    assert event.is_inactive is False
    assert event.attendee_emails == ["buyer@acme.com"]


class _FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _FakeHttp:
    calls = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, headers=None, params=None):
        _FakeHttp.calls.append(dict(params))
        return _FakeResponse({"items": [CONFIRMED, {"id": "gone", "status": "cancelled"}]})


def test_fetch_asks_google_for_deleted_events_and_returns_them(monkeypatch):
    async def no_refresh(token_data, client_id, client_secret, force=False):
        return {**token_data, "token": "t"}

    monkeypatch.setattr(google_calendar, "_refresh_token_if_needed", no_refresh)
    monkeypatch.setattr(google_calendar.httpx, "AsyncClient", _FakeHttp)
    _FakeHttp.calls = []

    events, _ = asyncio.run(google_calendar.fetch_upcoming_events(
        {"token": "t", "scopes": [google_calendar.CALENDAR_SCOPE]}, "id", "secret", include_cancelled=True,
    ))

    assert _FakeHttp.calls[0]["showDeleted"] == "true"
    assert {e.event_id for e in events} == {"e1", "gone"}

    _FakeHttp.calls = []
    events, _ = asyncio.run(google_calendar.fetch_upcoming_events(
        {"token": "t", "scopes": [google_calendar.CALENDAR_SCOPE]}, "id", "secret",
    ))
    assert "showDeleted" not in _FakeHttp.calls[0]
    assert [e.event_id for e in events] == ["e1"]


# ── sync: cancel the matching meeting, never create one ───────────────────────


class _Session:
    def __init__(self):
        self.added = []

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass


def _run_cancel(monkeypatch, existing, owner_user_id, event):
    async def find(session, source_id):
        assert source_id == f"gcal:{event.event_id}"
        return existing

    monkeypatch.setattr(calendar_sync, "_find_calendar_meeting", find)
    session = _Session()
    stats = asyncio.run(calendar_sync.sync_calendar_events(session, [event], "rep@beacon.li", owner_user_id))
    return stats, session


def _cancelled(event_id="e1"):
    return CalendarEvent(event_id=event_id, title="", start_dt=None, end_dt=None, status="cancelled")


def test_owners_cancellation_marks_the_meeting_cancelled(monkeypatch):
    owner = uuid4()
    meeting = SimpleNamespace(id=uuid4(), deal_id=None, status="scheduled", owner_user_id=owner, updated_at=None, synced_at=None)
    stats, session = _run_cancel(monkeypatch, meeting, owner, _cancelled())
    assert meeting.status == "cancelled"
    assert stats["meetings_cancelled"] == 1
    assert stats["meetings_created"] == 0


def test_owner_declining_cancels_too(monkeypatch):
    owner = uuid4()
    meeting = SimpleNamespace(id=uuid4(), deal_id=None, status="scheduled", owner_user_id=owner, updated_at=None, synced_at=None)
    declined = CalendarEvent(
        event_id="e1", title="Demo", start_dt=None, end_dt=None,
        attendee_emails=["buyer@acme.com"], self_declined=True,
    )
    _run_cancel(monkeypatch, meeting, owner, declined)
    assert meeting.status == "cancelled"


def test_another_attendee_removing_the_invite_does_not_cancel_it(monkeypatch):
    meeting = SimpleNamespace(id=uuid4(), deal_id=None, status="scheduled", owner_user_id=uuid4(), updated_at=None, synced_at=None)
    stats, _ = _run_cancel(monkeypatch, meeting, uuid4(), _cancelled())
    assert meeting.status == "scheduled"
    assert stats["meetings_cancelled"] == 0


def test_completed_meeting_is_never_reopened_as_cancelled(monkeypatch):
    owner = uuid4()
    meeting = SimpleNamespace(id=uuid4(), deal_id=None, status="completed", owner_user_id=owner, updated_at=None, synced_at=None)
    _run_cancel(monkeypatch, meeting, owner, _cancelled())
    assert meeting.status == "completed"


def test_cancellation_for_an_unknown_event_creates_nothing(monkeypatch):
    stats, session = _run_cancel(monkeypatch, None, uuid4(), _cancelled())
    assert stats["meetings_created"] == 0
    assert session.added == []


# ── sync: a rescheduled meeting the calendar moves ahead is on again ──────────

NOW = datetime(2026, 11, 3, 16, 0)


@pytest.mark.parametrize(
    "status, moved_to, then, source",
    [
        ("rescheduled", NOW + timedelta(days=2), "scheduled", None),
        ("rescheduled", NOW - timedelta(hours=1), "rescheduled", "manual"),
        ("no_show", NOW + timedelta(days=2), "scheduled", None),
        ("no_show", NOW - timedelta(hours=1), "no_show", "manual"),
        ("completed", NOW + timedelta(days=2), "completed", "manual"),
    ],
    ids=["moved ahead", "moved into the past", "a no-show moved ahead", "a no-show moved into the past", "held keeps its outcome"],
)
def test_only_a_rescheduled_or_no_show_meeting_moved_ahead_goes_back_to_scheduled(status, moved_to, then, source):
    meeting = SimpleNamespace(status=status, outcome_source="manual")
    calendar_sync.reopen_if_moved_ahead(meeting, moved_to, NOW)
    assert meeting.status == then and meeting.outcome_source == source


def test_a_cancellation_of_a_no_shows_new_time_is_seen():
    meeting = SimpleNamespace(status="no_show", outcome_source="manual", owner_user_id=None)
    assert calendar_sync.should_cancel_meeting(meeting, uuid4()) is False
    calendar_sync.reopen_if_moved_ahead(meeting, NOW + timedelta(days=2), NOW)
    assert calendar_sync.should_cancel_meeting(meeting, uuid4()) is True
