"""A result Studio posts is never lost to a bug in taking it in: it is kept whole on the run, the post answers 200, and a replay takes it in (10 Nov, run 78e098a0)."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest

from gtm.modules.sourcing import ingest, results, runs
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.sourcing_helpers import NOW, FakeStudio, account, output, rows

pytestmark = pytest.mark.asyncio


async def test_a_result_that_breaks_the_ingest_is_kept_and_answered_200_then_replayed_once_fixed(db_session, monkeypatch, caplog):
    studio = FakeStudio()
    queued = await runs.queue_run(db_session, "M1")
    await runs.tick(db_session, studio, NOW)
    body = {"workflow": "Sourcing 1", "crm_run_id": str(queued.id), "status": "succeeded", "output": json.dumps(output([account("kept.com", "Kept")]))}
    real = ingest.apply

    async def broken(*args: Any, **kwargs: Any):
        raise KeyError("usage")

    monkeypatch.setattr(ingest, "apply", broken)
    answer = await results.receive(db_session, body, NOW + timedelta(minutes=2))

    assert answer == {"ok": True, "stored": True, "taken_in": False}
    assert f"run {queued.id}" in caplog.text
    row = await db_session.get(StudioRunRecord, queued.id)
    await db_session.refresh(row)
    assert row.status == "failed" and row.output == body and "KeyError" in row.error and results.INGEST_ERROR in row.counts
    assert await rows(db_session) == []

    monkeypatch.setattr(ingest, "apply", real)
    assert await results.replay(db_session, queued.id, NOW + timedelta(minutes=30)) == {"ok": True}
    await db_session.refresh(row)
    assert row.status == "succeeded" and results.INGEST_ERROR not in (row.counts or {}) and [r.company_name for r in await rows(db_session)] == ["Kept"]
    # Nothing kept, nothing to replay.
    assert (await results.replay(db_session, queued.id, NOW))["replayed"] is False
