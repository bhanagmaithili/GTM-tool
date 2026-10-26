"""Shared Gmail inbox sync: no overlapping runs, no silently skipped messages.

Before: a message whose fetch failed came back as None and was dropped while
the Redis cursor still moved past it (lost forever); two runs could overlap on
the 3-minute schedule and race the check-then-insert dedupe; and a window with
more mail than one page held was truncated with a log line. Pure-logic tests —
fakes stand in for Gmail, Redis and the database.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app.clients import gmail_inbox
from app.clients.gmail_inbox import (
    EmailMessage,
    GmailInboxClient,
    InboxWindow,
    MessageFetchError,
    plan_window,
)
from app.services import inbox_cursor
from app.tasks import email_sync


# ── plan_window ───────────────────────────────────────────────────────────────


def test_plan_window_keeps_the_full_window_when_it_fits():
    calls = []

    def list_ids(after, before, limit):
        calls.append((after, before))
        return ["a", "b"], False

    window = plan_window(list_ids, after_epoch=1000, until_epoch=5000, cap=10)
    assert window == InboxWindow(after_epoch=1000, end_epoch=5000, message_ids=["a", "b"])
    assert calls == [(1000, 5000)]


def test_plan_window_halves_until_the_window_fits():
    def list_ids(after, before, limit):
        # More than `limit` messages unless the window is at most 1000s wide.
        return (["x"] * limit, True) if before - after > 1000 else (["y"], False)

    window = plan_window(list_ids, after_epoch=0, until_epoch=8000, cap=5, min_span_seconds=100)
    assert window.end_epoch == 1000
    assert window.message_ids == ["y"]
    assert window.overflow is False


def test_plan_window_reports_overflow_instead_of_looping_forever():
    window = plan_window(
        lambda after, before, limit: (["x"] * limit, True),
        after_epoch=0,
        until_epoch=10_000,
        cap=3,
        min_span_seconds=900,
    )
    assert window.overflow is True
    assert window.end_epoch - window.after_epoch <= 900


# ── GmailInboxClient ──────────────────────────────────────────────────────────


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


class FakeMessagesApi:
    def __init__(self, pages=None, get_results=None):
        self.pages = list(pages or [])
        self.list_params = []
        self.get_results = dict(get_results or {})
        self.get_calls: dict[str, int] = {}

    def list(self, **params):
        self.list_params.append(params)
        return _Call(lambda: self.pages.pop(0))

    def get(self, *, userId, id, format):
        def run():
            self.get_calls[id] = self.get_calls.get(id, 0) + 1
            outcomes = self.get_results[id]
            outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return _Call(run)


class FakeService:
    def __init__(self, messages_api):
        self._messages = messages_api

    def users(self):
        return SimpleNamespace(messages=lambda: self._messages)


def _client_with(messages_api) -> GmailInboxClient:
    client = GmailInboxClient(inbox="sales@beacon.li", token_payload={"token": "t"})
    client._api = FakeService(messages_api)
    return client


class _HttpError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.resp = SimpleNamespace(status=status)


def _raw_message(internal_ms="1700000000000"):
    return {
        "threadId": "t1",
        "internalDate": internal_ms,
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "Message-ID", "value": "<m1@x>"},
                {"name": "From", "value": "Ann <ann@acme.com>"},
                {"name": "To", "value": "sales@beacon.li"},
                {"name": "Subject", "value": "Hi"},
            ],
            "body": {"data": "aGVsbG8="},
        },
    }


def test_list_message_ids_reports_truncation():
    api = FakeMessagesApi(pages=[{"messages": [{"id": "1"}, {"id": "2"}], "nextPageToken": "p2"}])
    ids, truncated = _client_with(api).list_message_ids(after_epoch=10, before_epoch=20, limit=2)
    assert ids == ["1", "2"]
    assert truncated is True
    assert api.list_params[0]["q"] == "after:10 before:20"


def test_list_message_ids_follows_pages_to_the_end():
    api = FakeMessagesApi(pages=[
        {"messages": [{"id": "1"}], "nextPageToken": "p2"},
        {"messages": [{"id": "2"}]},
    ])
    ids, truncated = _client_with(api).list_message_ids(after_epoch=10, limit=50)
    assert ids == ["1", "2"]
    assert truncated is False


def test_fetch_message_retries_a_transient_failure(monkeypatch):
    monkeypatch.setattr(gmail_inbox.time, "sleep", lambda _s: None)
    api = FakeMessagesApi(get_results={"g1": [_HttpError(503), _raw_message()]})
    msg = _client_with(api).fetch_message("g1")
    assert api.get_calls["g1"] == 2
    assert msg.message_id == "<m1@x>"
    assert msg.from_addr == "ann@acme.com"
    assert msg.internal_date == 1_700_000_000


def test_fetch_message_returns_none_for_a_deleted_message():
    api = FakeMessagesApi(get_results={"g1": [_HttpError(404)]})
    assert _client_with(api).fetch_message("g1") is None
    assert api.get_calls["g1"] == 1


def test_fetch_message_raises_after_exhausting_retries(monkeypatch):
    monkeypatch.setattr(gmail_inbox.time, "sleep", lambda _s: None)
    api = FakeMessagesApi(get_results={"g1": [_HttpError(500)]})
    with pytest.raises(MessageFetchError):
        _client_with(api).fetch_message("g1")
    assert api.get_calls["g1"] == gmail_inbox.FETCH_ATTEMPTS


# ── cursor rule ───────────────────────────────────────────────────────────────


def test_cursor_moves_to_the_window_end_when_nothing_failed():
    assert inbox_cursor.next_cursor(window_end=5000, last_epoch=4000, held_failures=[]) == 5000


def test_cursor_holds_just_before_the_oldest_failed_message():
    assert inbox_cursor.next_cursor(window_end=5000, last_epoch=4000, held_failures=[4700, 4500]) == 4499


def test_cursor_does_not_move_when_a_failed_message_has_no_date():
    assert inbox_cursor.next_cursor(window_end=5000, last_epoch=4000, held_failures=[4700, None]) == 4000


# ── task wiring ───────────────────────────────────────────────────────────────


def test_overlapping_run_is_skipped(monkeypatch):
    @contextmanager
    def held_lock(name, ttl):
        assert name == email_sync.SHARED_INBOX_LOCK
        assert ttl > email_sync.SHARED_INBOX_TIME_LIMIT
        yield False

    monkeypatch.setattr("app.core.locks.single_run_lock", held_lock)
    ran = []
    monkeypatch.setattr(email_sync, "_async_sync", lambda: ran.append(True))
    result = email_sync.sync_gmail_inbox.run()
    assert result["status"] == "skipped"
    assert ran == []


class RecordingSession:
    def __init__(self, settings_row=None):
        self.settings_row = settings_row
        self.executed = []
        self.added = []
        self.gets = []
        self.commits = 0
        self.rollbacks = 0

    async def execute(self, stmt, params=None):
        self.executed.append((str(stmt), params))
        return SimpleNamespace(first=lambda: None, scalars=lambda: SimpleNamespace(first=lambda: None))

    async def get(self, model, ident):
        self.gets.append((model, ident))
        return self.settings_row

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


async def test_tagged_send_without_a_prospect_never_loads_a_null_contact():
    """B22: session.get(Contact, None) was the prod 'fully NULL primary key' SAWarning."""
    session = RecordingSession()
    msg = EmailMessage(message_id="<m@x>", gmail_id="g", from_addr="rep@beacon.li", to_addrs=["a@b.com"])
    created = await email_sync._record_zippy_tagged_email(session, msg, contact_id=None)
    assert created is True
    assert all(ident is not None for _model, ident in session.gets)


async def test_tagged_send_takes_the_message_lock_before_its_dedupe_check():
    session = RecordingSession()
    msg = EmailMessage(message_id="<m@x>", gmail_id="g", from_addr="rep@beacon.li")
    await email_sync._record_zippy_tagged_email(session, msg, contact_id=None)
    first_sql, params = session.executed[0]
    assert "pg_advisory_xact_lock" in first_sql
    assert params["mid"] == "<m@x>"


# ── one full run with fakes ───────────────────────────────────────────────────


class FakeRedis:
    def __init__(self, cursor=None):
        self.store = {} if cursor is None else {email_sync.REDIS_KEY_LAST_SYNC: str(cursor)}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value):
        self.store[key] = value

    def incr(self, key):
        self.store[key] = str(int(self.store.get(key, "0")) + 1)
        return int(self.store[key])

    def expire(self, key, ttl):
        pass

    def delete(self, key):
        self.store.pop(key, None)

    def close(self):
        pass


def _install_fakes(monkeypatch, *, redis_client, messages, fetch_errors=(), process=None):
    import redis
    import sqlalchemy.ext.asyncio as sa_asyncio
    import sqlalchemy.orm as sa_orm

    settings_row = SimpleNamespace(
        gmail_shared_inbox="zippy@beacon.li",
        gmail_token_data={"token": "t"},
        sync_schedule_settings={},
        gmail_last_error=None,
    )
    sessions: list[RecordingSession] = []

    def session_factory():
        session = RecordingSession(settings_row)
        sessions.append(session)
        return session

    class _Engine:
        async def dispose(self):
            pass

    monkeypatch.setattr(sa_asyncio, "create_async_engine", lambda *a, **k: _Engine())
    monkeypatch.setattr(sa_orm, "sessionmaker", lambda *a, **k: session_factory)
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(lambda *a, **k: redis_client))

    by_id = {m.gmail_id: m for m in messages}

    class FakeClient:
        def __init__(self, inbox, token_payload):
            self.updated_token_payload = None

        def list_window(self, *, after_epoch, until_epoch, cap, min_span_seconds=900):
            ids = [m.gmail_id for m in messages] + list(fetch_errors)
            return InboxWindow(after_epoch=after_epoch, end_epoch=until_epoch, message_ids=ids)

        def fetch_message(self, gmail_id):
            if gmail_id in fetch_errors:
                raise MessageFetchError(gmail_id, "HTTP 500")
            return by_id[gmail_id]

    monkeypatch.setattr(gmail_inbox, "GmailInboxClient", FakeClient)

    async def default_process(session, msg, **kwargs):
        return 1

    monkeypatch.setattr(email_sync, "_process_shared_message", process or default_process)

    async def no_refresh(*a, **k):
        return None

    monkeypatch.setattr("app.services.tasks.refresh_system_tasks_for_entity", no_refresh)
    monkeypatch.setattr(email_sync.time, "time", lambda: 10_000)
    return settings_row, sessions


def test_clean_run_advances_the_cursor_to_the_window_end(monkeypatch):
    r = FakeRedis(cursor=9_000)
    msgs = [EmailMessage(message_id=f"<{i}>", gmail_id=f"g{i}", internal_date=9_500 + i) for i in range(3)]
    settings_row, _ = _install_fakes(monkeypatch, redis_client=r, messages=msgs)

    result = asyncio.run(email_sync._async_sync())

    assert result["activities_created"] == 3
    assert result["messages_failed"] == 0
    assert r.store[email_sync.REDIS_KEY_LAST_SYNC] == "10000"
    assert settings_row.gmail_last_error is None


def test_failed_message_is_counted_and_holds_the_cursor(monkeypatch):
    r = FakeRedis(cursor=9_000)
    msgs = [
        EmailMessage(message_id="<ok>", gmail_id="ok", internal_date=9_400),
        EmailMessage(message_id="<bad>", gmail_id="bad", internal_date=9_600),
    ]

    async def process(session, msg, **kwargs):
        if msg.gmail_id == "bad":
            raise RuntimeError("poison")
        return 1

    settings_row, sessions = _install_fakes(monkeypatch, redis_client=r, messages=msgs, process=process)

    result = asyncio.run(email_sync._async_sync())

    assert result["messages_failed"] == 1
    assert result["activities_created"] == 1
    # Held just before the failed message, so the next run reads it again.
    assert r.store[email_sync.REDIS_KEY_LAST_SYNC] == "9599"
    assert "will be retried" in settings_row.gmail_last_error
    # The good message still committed; only the bad one rolled back.
    work_session = sessions[1]
    assert work_session.rollbacks == 1
    assert work_session.commits >= 2


def test_unfetchable_message_keeps_the_cursor_where_it_was(monkeypatch):
    r = FakeRedis(cursor=9_000)
    msgs = [EmailMessage(message_id="<ok>", gmail_id="ok", internal_date=9_400)]
    _install_fakes(monkeypatch, redis_client=r, messages=msgs, fetch_errors=("lost",))

    result = asyncio.run(email_sync._async_sync())

    assert result["messages_failed"] == 1
    assert r.store[email_sync.REDIS_KEY_LAST_SYNC] == "9000"


def test_a_message_that_keeps_failing_is_eventually_let_go(monkeypatch):
    r = FakeRedis(cursor=9_000)
    r.store[f"{email_sync.FAILURE_KEY_PREFIX}:bad"] = str(inbox_cursor.MAX_MESSAGE_ATTEMPTS - 1)
    msgs = [EmailMessage(message_id="<bad>", gmail_id="bad", internal_date=9_600)]

    async def process(session, msg, **kwargs):
        raise RuntimeError("poison")

    settings_row, _ = _install_fakes(monkeypatch, redis_client=r, messages=msgs, process=process)

    result = asyncio.run(email_sync._async_sync())

    assert result["messages_given_up"] == 1
    assert r.store[email_sync.REDIS_KEY_LAST_SYNC] == "10000"
    assert "skipped after" in settings_row.gmail_last_error
