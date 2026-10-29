"""tl;dv sync: transcripts that arrive late, older meetings, long calls.

Bugs pinned here:
* A meeting synced before tl;dv had its transcript got the TITLE as fallback
  summary, counted as "already synced", and was never re-synced — even when
  the TranscriptReady webhook delivered the transcript.
* Polling read 2 pages x 10 meetings per run, so after an outage or on a first
  run older meetings were never reached.
* Only the first 12k characters of a transcript were analysed.
* The cursor was written by rewriting the whole sync_schedule_settings blob.
* tl;dv's notes moved to /notes; calls synced before we read them fetch them once.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.services import tldv_sync
from app.tasks import tldv_sync as tldv_task


class _Proceeded(Exception):
    """Raised by a fake to prove the sync went past the skip check."""


class FakeClient:
    mock = False

    def __init__(self, transcript=None, pages=None, notes=None):
        self.transcript = transcript if transcript is not None else {}
        self.transcript_calls = 0
        self.notes = notes if notes is not None else {}
        self.notes_calls = 0
        self.pages = pages or []
        self.list_calls = []

    async def get_meeting(self, meeting_id):
        return {"id": meeting_id, "name": "Acme <> Beacon"}

    async def get_transcript(self, meeting_id):
        self.transcript_calls += 1
        return self.transcript

    async def get_highlights(self, meeting_id):
        raise _Proceeded()

    async def get_notes(self, meeting_id):
        self.notes_calls += 1
        return self.notes

    async def list_meetings(self, *, page, page_size):
        self.list_calls.append(page)
        if page > len(self.pages):
            return {"results": [], "pages": len(self.pages)}
        return {"results": self.pages[page - 1], "pages": len(self.pages)}


def _meeting(**kw):
    base = dict(title="Acme <> Beacon", ai_summary="Acme <> Beacon", research_data=None)
    base.update(kw)
    return SimpleNamespace(**base)


TRANSCRIPT = {"data": [{"speaker": "Ann", "text": "We agreed to start the pilot next week."}]}


class FakeSession:
    def __init__(self):
        self.commits = 0

    def add(self, row):
        pass

    async def commit(self):
        self.commits += 1


def _run_sync(monkeypatch, existing, client, preloaded_transcript=None, session=None):
    async def find(session, meeting_id):
        return existing

    monkeypatch.setattr(tldv_sync, "_find_existing_meeting", find)
    return asyncio.run(
        tldv_sync.sync_tldv_meeting(
            session or object(),
            meeting_id="m1",
            client=client,
            preloaded_meeting={"id": "m1", "name": "Acme <> Beacon"},
            preloaded_transcript=preloaded_transcript,
        )
    )


def test_meeting_with_a_stored_transcript_is_skipped_without_api_calls(monkeypatch):
    existing = _meeting(ai_summary="Pilot agreed", research_data={"tldv": {"transcript": TRANSCRIPT, "notes": {}}})
    client = FakeClient()
    result = _run_sync(monkeypatch, existing, client)
    assert result["reason"] == "already_synced"
    assert client.transcript_calls == 0 and client.notes_calls == 0


def test_a_call_synced_before_notes_fetches_them_once(monkeypatch):
    existing = _meeting(ai_summary="Pilot agreed", raw_notes="Old highlights", research_data={"tldv": {"transcript": TRANSCRIPT}})
    client, session = FakeClient(notes={"markdownContent": "## Summary\nPilot agreed.", "topics": []}), FakeSession()
    assert _run_sync(monkeypatch, existing, client, session=session)["reason"] == "already_synced"
    assert existing.research_data["tldv"]["notes"]["markdownContent"].startswith("## Summary")
    assert existing.research_data["tldv"]["transcript"] == TRANSCRIPT and existing.raw_notes == "## Summary\nPilot agreed."
    _run_sync(monkeypatch, existing, client, session=session)
    assert (client.notes_calls, client.transcript_calls, session.commits) == (1, 0, 1)  # once, and nothing else re-run


def test_notes_tldv_doesnt_answer_are_tried_again(monkeypatch):
    existing = _meeting(ai_summary="Pilot agreed", research_data={"tldv": {"transcript": TRANSCRIPT}})

    class Down(FakeClient):
        async def get_notes(self, meeting_id):
            self.notes_calls += 1
            raise tldv_sync.TldvError("tl;dv is down", status_code=503)

    client, session = Down(), FakeSession()
    _run_sync(monkeypatch, existing, client, session=session)
    _run_sync(monkeypatch, existing, client, session=session)
    assert client.notes_calls == 2 and "notes" not in existing.research_data["tldv"] and session.commits == 0


def test_title_fallback_summary_is_resynced_once_the_transcript_exists(monkeypatch):
    existing = _meeting(research_data={"tldv": {"transcript": {}}})
    client = FakeClient(transcript=TRANSCRIPT)
    with pytest.raises(_Proceeded):
        _run_sync(monkeypatch, existing, client)


def test_meeting_still_without_a_transcript_is_not_reanalysed(monkeypatch):
    existing = _meeting(research_data={"tldv": {"transcript": {}}})
    client = FakeClient(transcript={})
    result = _run_sync(monkeypatch, existing, client)
    assert result["reason"] == "awaiting_transcript"


def test_a_transcript_passed_in_always_resyncs(monkeypatch):
    existing = _meeting(ai_summary="Pilot agreed", research_data={"tldv": {"transcript": TRANSCRIPT}})
    with pytest.raises(_Proceeded):
        _run_sync(monkeypatch, existing, FakeClient(), preloaded_transcript=TRANSCRIPT)


def test_legacy_row_with_a_real_summary_counts_as_synced():
    assert tldv_sync._has_synced_transcript(_meeting(ai_summary="Pilot agreed for Q3")) is True
    assert tldv_sync._has_synced_transcript(_meeting()) is False


def test_long_transcripts_keep_their_closing_minutes():
    text = "A" * 20_000 + "NEXT STEPS: send pricing"
    clipped = tldv_sync._head_and_tail(text)
    assert len(clipped) <= tldv_sync.ANALYSIS_CHAR_BUDGET
    assert clipped.startswith("A")
    assert clipped.endswith("NEXT STEPS: send pricing")
    assert tldv_sync._head_and_tail("short") == "short"


# ── history: page by time, oldest first ───────────────────────────────────────


def _history_fakes(monkeypatch, pages):
    client = FakeClient(pages=pages)
    monkeypatch.setattr(tldv_sync, "TldvClient", lambda: client)

    async def enabled(session):
        return True

    monkeypatch.setattr(tldv_sync, "_is_tldv_sync_enabled", enabled)
    synced = []

    async def fake_sync(session, *, meeting_id, client, preloaded_meeting, stats):
        synced.append(meeting_id)

    monkeypatch.setattr(tldv_sync, "sync_tldv_meeting", fake_sync)
    return client, synced


def _page(*items):
    return [{"id": mid, "happenedAt": at.isoformat()} for mid, at in items]


class _Session:
    async def rollback(self):
        pass


def test_history_pages_until_the_cutoff_and_processes_oldest_first(monkeypatch):
    now = datetime.utcnow()
    since = now - timedelta(days=10)
    pages = [
        _page(("m5", now - timedelta(days=1)), ("m4", now - timedelta(days=2))),
        _page(("m3", now - timedelta(days=4)), ("m2", now - timedelta(days=6))),
        _page(("m1", now - timedelta(days=9)), ("old", now - timedelta(days=30))),
        _page(("older", now - timedelta(days=40))),
    ]
    client, synced = _history_fakes(monkeypatch, pages)

    result = asyncio.run(tldv_sync.sync_tldv_history(_Session(), page_size=2, since=since))

    # Three pages: far beyond the old 2-page budget, and no further than the cutoff.
    assert client.list_calls == [1, 2, 3]
    assert synced == ["m1", "m2", "m3", "m4", "m5"]
    assert result["truncated"] is False
    assert result["resume_from"] is None


def test_history_out_of_time_reports_where_to_resume(monkeypatch):
    now = datetime.utcnow()
    pages = [_page(("new", now - timedelta(hours=1)), ("mid", now - timedelta(hours=2)), ("old", now - timedelta(hours=3)))]
    _client, synced = _history_fakes(monkeypatch, pages)
    ticks = iter([0, 0, 0, 100])
    monkeypatch.setattr(tldv_sync, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    result = asyncio.run(
        tldv_sync.sync_tldv_history(
            _Session(), page_size=5, since=now - timedelta(days=1), time_budget_seconds=10
        )
    )
    assert synced == ["old", "mid"]
    assert result["stopped_early"] is True
    assert result["resume_from"].startswith((now - timedelta(hours=1)).isoformat()[:13])


# ── task cursor ───────────────────────────────────────────────────────────────


def test_cursor_prefers_the_block_and_falls_back_to_the_legacy_key():
    assert tldv_task.read_cursor({"tldv_sync": {"last_synced_at": "2026-10-20T10:00:00"}}) == datetime(2026, 10, 20, 10)
    assert tldv_task.read_cursor({"tldv_last_synced_at": "2026-10-01T00:00:00"}) == datetime(2026, 10, 1)
    assert tldv_task.read_cursor({}) is None


def test_cursor_target_stops_at_the_resume_point():
    result = {
        "sync_started_at": "2026-10-20T12:00:00",
        "resume_from": "2026-10-20T08:00:00",
        "first_failed_at": None,
    }
    assert tldv_task.cursor_target(result, None) == datetime(2026, 10, 20, 8)


def test_cursor_target_holds_at_the_first_failure():
    result = {
        "sync_started_at": "2026-10-20T12:00:00",
        "first_failed_at": "2026-10-20T09:30:00",
    }
    assert tldv_task.cursor_target(result, None) == datetime(2026, 10, 20, 9, 30)


def test_task_writes_its_cursor_through_merge_sync_settings_block(monkeypatch):
    import sqlalchemy.ext.asyncio as sa_asyncio
    import sqlalchemy.orm as sa_orm

    row = SimpleNamespace(sync_schedule_settings={"tldv_sync_enabled": True, "sales_report": {"k": 1}})

    class _Result:
        def scalar_one_or_none(self):
            return row

    class _TaskSession:
        commits = 0

        async def execute(self, stmt, params=None):
            return _Result()

        async def commit(self):
            _TaskSession.commits += 1

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class _Engine:
        async def dispose(self):
            pass

    monkeypatch.setattr(sa_asyncio, "create_async_engine", lambda *a, **k: _Engine())
    monkeypatch.setattr(sa_orm, "sessionmaker", lambda *a, **k: _TaskSession)
    monkeypatch.setattr("app.clients.tldv.TldvClient", lambda: SimpleNamespace(mock=False))

    async def fake_history(session, **kwargs):
        assert kwargs["max_pages"] is None
        assert kwargs["time_budget_seconds"] == tldv_task.TLDV_RUN_BUDGET_SECONDS
        return {"sync_started_at": "2026-10-20T12:00:00"}

    monkeypatch.setattr(tldv_sync, "sync_tldv_history", fake_history)
    merged = []

    async def fake_merge(session, block_key, fields):
        merged.append((block_key, fields))

    monkeypatch.setattr("app.services.sync_settings.merge_sync_settings_block", fake_merge)

    asyncio.run(tldv_task._async_sync())

    assert merged == [("tldv_sync", {"last_synced_at": "2026-10-20T12:00:00"})]
    # The whole-blob rewrite is gone: the row object was never reassigned.
    assert row.sync_schedule_settings == {"tldv_sync_enabled": True, "sales_report": {"k": 1}}
