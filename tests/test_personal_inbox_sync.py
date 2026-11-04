"""Personal inbox sync: resumable backfill and creator-independent dedupe.

Before: a backfill fetched up to 2,000 messages and processed them in ONE
transaction under a 25-minute limit — a timeout rolled everything back and the
next run re-billed the same Haiku calls forever, and past 2,000 messages the
rest was dropped while the backfill was marked complete. Dedupe keyed on
created_by_id, so an email the shared inbox (or a CC'd teammate) had already
logged was logged again. Pure-logic tests with fakes; no DB/Redis/network.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.clients import gmail_inbox
from app.clients.gmail_inbox import EmailMessage, InboxWindow
from app.services import personal_email_sync as pes
from app.tasks import personal_email_sync as task_mod


class _Result:
    def __init__(self, rows=None, first=None):
        self._rows = rows or []
        self._first = first

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._rows), first=lambda: self._first)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._first

    def scalar_one_or_none(self):
        return self._first


class FakeSession:
    """Answers the preload queries with empty tables and the dedupe query from
    ``logged_ids`` (Message-IDs that already have an activity)."""

    def __init__(self, logged_ids=()):
        self.logged_ids = set(logged_ids)
        self.statements: list[str] = []
        self.commits = 0
        self.rollbacks = 0
        self.refreshed = []
        self.added = []

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.statements.append(sql)
        if "pg_advisory_xact_lock" in sql:
            return _Result()
        if "activities.email_message_id" in sql:
            compiled = stmt.compile()
            mids = {v for v in compiled.params.values() if isinstance(v, str)}
            hit = bool(mids & self.logged_ids)
            return _Result(first=("existing",) if hit else None)
        return _Result()

    async def get(self, model, ident):
        return None

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def refresh(self, obj):
        self.refreshed.append(obj)


def _connection():
    return SimpleNamespace(id="c1", email_address="rep@beacon.li", token_data={"token": "t"})


def _user():
    return SimpleNamespace(id="u1")


def _msg(mid, internal_date=0, sender="buyer@acme.com"):
    return EmailMessage(
        message_id=mid,
        gmail_id=mid.strip("<>"),
        subject="Pricing",
        from_addr=sender,
        to_addrs=["rep@beacon.li"],
        body_text="Can you send the pricing?",
        internal_date=internal_date,
    )


def _forbid_ai(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("AI/Docs must not be called for an already-logged email")

    monkeypatch.setattr(pes, "fetch_google_doc_context", boom)
    monkeypatch.setattr(pes, "_ai_classify_email", boom)
    monkeypatch.setattr(pes, "_generate_email_summary", boom)


def _no_aliases(monkeypatch):
    async def none(*a, **k):
        return False

    monkeypatch.setattr(pes.mailbox_capture, "alias_mail", none)  # the fake session answers no queries


async def test_email_logged_by_another_writer_is_skipped_before_any_ai_spend(monkeypatch):
    _forbid_ai(monkeypatch)
    _no_aliases(monkeypatch)
    session = FakeSession(logged_ids={"<shared@x>"})

    stats = await pes.process_personal_emails(session, [_msg("<shared@x>")], _connection(), _user())

    assert stats["activities_created"] == 0
    assert stats["emails_failed"] == 0
    dedupe_sql = [s for s in session.statements if "activities.email_message_id" in s]
    assert dedupe_sql, "expected an up-front dedupe query"
    # Keyed on the message, not on which mailbox logged it.
    assert all("created_by_id" not in s for s in dedupe_sql)


async def test_dedupe_check_runs_under_the_message_lock(monkeypatch):
    _forbid_ai(monkeypatch)
    _no_aliases(monkeypatch)
    session = FakeSession(logged_ids={"<shared@x>"})
    await pes.process_personal_emails(session, [_msg("<shared@x>")], _connection(), _user())
    lock_at = next(i for i, s in enumerate(session.statements) if "pg_advisory_xact_lock" in s)
    dedupe_at = next(i for i, s in enumerate(session.statements) if "activities.email_message_id" in s)
    assert lock_at < dedupe_at


async def test_failing_message_is_rolled_back_alone_and_reported(monkeypatch):
    calls = []

    async def docs(body_text, **kwargs):
        calls.append(body_text)
        if "boom" in body_text:
            raise RuntimeError("Docs API down")
        return [], kwargs.get("token_data")

    monkeypatch.setattr(pes, "fetch_google_doc_context", docs)

    async def no_ai(*a, **k):
        return None

    async def no_link(*a, **k):
        return pes.link_resolver.Link()

    monkeypatch.setattr(pes, "_ai_classify_email", no_ai)
    monkeypatch.setattr(pes, "_generate_email_summary", no_ai)
    monkeypatch.setattr(pes.link_resolver, "resolve", no_link)  # the fake session answers no queries
    _no_aliases(monkeypatch)

    bad = _msg("<bad@x>")
    bad.body_text = "boom"
    good = _msg("<good@x>")
    session = FakeSession()
    connection, user = _connection(), _user()
    done = []

    async def on_done(msg, ok):
        done.append((msg.message_id, ok))

    stats = await pes.process_personal_emails(session, [bad, good], connection, user, on_message_done=on_done)

    assert done == [("<bad@x>", False), ("<good@x>", True)]
    assert stats["emails_failed"] == 1
    assert stats["emails_processed"] == 2
    assert session.rollbacks == 1
    # rollback() expires instances; both are reloaded before the next message.
    assert connection in session.refreshed and user in session.refreshed


async def test_should_stop_ends_the_batch_early(monkeypatch):
    _forbid_ai(monkeypatch)
    session = FakeSession(logged_ids={"<a@x>", "<b@x>"})
    seen = []

    async def on_done(msg, ok):
        seen.append(msg.message_id)

    stats = await pes.process_personal_emails(
        session,
        [_msg("<a@x>"), _msg("<b@x>")],
        _connection(),
        _user(),
        on_message_done=on_done,
        should_stop=lambda: len(seen) >= 1,
    )
    assert stats["stopped_early"] is True
    assert seen == ["<a@x>"]


# ── task: windowed, resumable backfill ────────────────────────────────────────


class TaskSession:
    def __init__(self, connection, user):
        self.connection = connection
        self.user = user
        self.commits = 0

    async def get(self, model, ident):
        return self.connection if model.__name__ == "UserEmailConnection" else self.user

    def add(self, obj):
        pass

    async def commit(self):
        self.commits += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


NOW = 10_000_000


def _install_task_fakes(monkeypatch, *, connection, windows, budget_after_messages=None):
    import redis
    import sqlalchemy.ext.asyncio as sa_asyncio
    import sqlalchemy.orm as sa_orm

    user = SimpleNamespace(id="u1", is_active=True)
    session = TaskSession(connection, user)

    class _Engine:
        async def dispose(self):
            pass

    monkeypatch.setattr(sa_asyncio, "create_async_engine", lambda *a, **k: _Engine())
    monkeypatch.setattr(sa_orm, "sessionmaker", lambda *a, **k: (lambda: session))

    class _Redis:
        def incr(self, key):
            return 1

        def expire(self, key, ttl):
            pass

        def delete(self, key):
            pass

    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(lambda *a, **k: _Redis()))

    listed = []
    queue = list(windows)

    class FakeClient:
        def __init__(self, inbox, token_payload):
            self.updated_token_payload = None
            self.by_id = {}

        def list_window(self, *, after_epoch, until_epoch, cap, min_span_seconds=900):
            listed.append((after_epoch, until_epoch))
            end, msgs = queue.pop(0)
            for m in msgs:
                self.by_id[m.gmail_id] = m
            return InboxWindow(after_epoch=after_epoch, end_epoch=end, message_ids=[m.gmail_id for m in msgs])

        def fetch_message(self, gmail_id):
            return self.by_id[gmail_id]

    monkeypatch.setattr(gmail_inbox, "GmailInboxClient", FakeClient)

    processed = []

    async def fake_process(*, session, messages, connection, sync_user, on_message_done, should_stop, fetch_attachment=None):
        stats = {"emails_processed": 0, "emails_failed": 0, "activities_created": 0}
        for msg in messages:
            if should_stop():
                stats["stopped_early"] = True
                break
            processed.append(msg.gmail_id)
            stats["emails_processed"] += 1
            await on_message_done(msg, True)
        return stats

    monkeypatch.setattr(pes, "process_personal_emails", fake_process)

    async def no_calendar(*a, **k):
        return None

    monkeypatch.setattr(task_mod, "_sync_calendar", no_calendar)
    monkeypatch.setattr(task_mod.time, "time", lambda: NOW)
    if budget_after_messages is not None:

        def fake_monotonic():
            # The run's time budget runs out once N messages were processed.
            return 0 if len(processed) < budget_after_messages else 10_000

        monkeypatch.setattr(task_mod.time, "monotonic", fake_monotonic)
    return session, listed, processed


def _conn(**kw):
    base = dict(
        id="c1",
        user_id="u1",
        is_active=True,
        email_address="rep@beacon.li",
        token_data={"token": "t"},
        last_sync_epoch=None,
        backfill_completed=False,
        backfill_days=90,
        last_error=None,
        updated_at=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_backfill_walks_forward_window_by_window_until_caught_up(monkeypatch):
    connection = _conn()
    now = NOW
    start = now - 90 * 86400
    w1 = [EmailMessage(message_id=f"<a{i}>", gmail_id=f"a{i}", internal_date=start + 10 + i) for i in range(3)]
    w2 = [EmailMessage(message_id=f"<b{i}>", gmail_id=f"b{i}", internal_date=start + 50_000 + i) for i in range(2)]
    session, listed, processed = _install_task_fakes(
        monkeypatch, connection=connection, windows=[(start + 40_000, w1), (now, w2)]
    )

    result = asyncio.run(task_mod._async_sync_inbox("c1"))

    assert processed == ["a0", "a1", "a2", "b0", "b1"]
    assert result["caught_up"] is True
    assert connection.backfill_completed is True
    assert connection.last_sync_epoch == now
    # The second window starts from the first window's end (minus the overlap).
    assert listed[1][0] == start + 40_000 - gmail_inbox.WINDOW_OVERLAP_SECONDS


def test_backfill_not_marked_complete_when_the_run_stops_before_the_present(monkeypatch):
    connection = _conn()
    now = NOW
    start = now - 90 * 86400
    w1 = [EmailMessage(message_id="<a>", gmail_id="a", internal_date=start + 10)]
    w2 = [EmailMessage(message_id="<b>", gmail_id="b", internal_date=start + 50_000)]
    _session, _listed, processed = _install_task_fakes(
        monkeypatch,
        connection=connection,
        windows=[(start + 40_000, w1), (now, w2)],
        budget_after_messages=1,
    )

    result = asyncio.run(task_mod._async_sync_inbox("c1"))

    assert processed == ["a"]
    assert result["caught_up"] is False
    assert connection.backfill_completed is False
    # Progress is persisted, so the next run resumes after window 1.
    assert connection.last_sync_epoch == start + 40_000


def test_incremental_run_starts_from_the_saved_cursor(monkeypatch):
    connection = _conn(last_sync_epoch=NOW - 1_000, backfill_completed=True)
    _session, listed, _processed = _install_task_fakes(
        monkeypatch, connection=connection, windows=[(NOW, [])]
    )
    asyncio.run(task_mod._async_sync_inbox("c1"))
    assert listed[0][0] == NOW - 1_000 - gmail_inbox.WINDOW_OVERLAP_SECONDS
    assert connection.last_sync_epoch == NOW
