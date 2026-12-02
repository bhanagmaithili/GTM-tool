"""TSIA research on a blog slot: a click queues ONE Studio run of the TSIA agent (behind the slot being switched on, a small daily limit and one run at a time), the answer is read tolerantly and only tsia.com pages are kept, the author keeps or drops each finding, and only the kept ones reach the writer with their TSIA links."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.integrations.studio import StudioError
from gtm.modules.content_plan import trending, tsia, tsia_slot
from gtm.modules.content_sequences import research_inputs
from gtm.modules.sourcing import runs as studio_runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.test_gtm_research_v2 import _slot

NOW = datetime(2026, 12, 2, 9, 0)
ANSWER = {"findings": [
    {"title": "AI in professional services", "url": "https://www.tsia.com/blog/ai-in-ps", "summary": "Firms are piloting AI for scoping.", "stat": "41% of firms pilot AI"},
    {"title": "Services margins", "url": "https://tsia.com/research/margins", "summary": "Margins are under pressure."},
    {"title": "Not TSIA", "url": "https://gartner.com/x", "summary": "dropped"},
    {"title": "Repeat", "url": "https://www.tsia.com/blog/ai-in-ps", "summary": "dropped"},
], "ideas": ["Why AI scoping beats spreadsheets", "What TSIA data says about margins"]}


async def _on(session, *, enabled=True):
    slot = await session.get(StudioJobSlotRecord, tsia.SLOT)
    if slot is None:
        slot = StudioJobSlotRecord(key=tsia.SLOT, kind="agent", studio_id="6b0fc3138f053a402a30c440", enabled=enabled, schedule="")
        session.add(slot)
    slot.kind, slot.studio_id, slot.enabled = "agent", "6b0fc3138f053a402a30c440", enabled
    await session.flush()


async def _studio(session):
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == tsia.SLOT))).all())


def test_findings_are_read_from_json_from_nested_answers_and_from_text_and_only_tsia_pages_stay():
    items, ideas = tsia_slot.findings_in(ANSWER)
    assert [i["url"] for i in items] == ["https://www.tsia.com/blog/ai-in-ps", "https://tsia.com/research/margins"] and items[0]["stat"] == "41% of firms pilot AI" and all(i["kept"] for i in items)
    assert ideas == ["Why AI scoping beats spreadsheets", "What TSIA data says about margins"]
    assert [i["url"] for i in tsia_slot.findings_in({"result": {"output": '```json\n{"findings": [{"title": "A", "url": "https://www.tsia.com/a"}]}\n```'}})[0]] == ["https://www.tsia.com/a"]
    table = "| Finding | Source |\n|---|---|\n| Services teams adopt AI | https://www.tsia.com/blog/adopt |\n- [Margins fall](https://www.tsia.com/blog/margins): pressure builds\nsee https://example.com/x"
    got = tsia_slot.findings_in(table)[0]
    assert [(i["title"], i["url"]) for i in got] == [("Services teams adopt AI", "https://www.tsia.com/blog/adopt"), ("Margins fall", "https://www.tsia.com/blog/margins")]
    assert tsia_slot.findings_in(None) == ([], []) and tsia_slot.findings_in({"findings": "none"}) == ([], [])


async def test_a_click_queues_one_studio_run_counts_it_and_shows_running(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    shown = await tsia.start(db_session, run, None, NOW)
    assert (shown.state, shown.topic, shown.runs_left_today, shown.can_run) == ("running", "Why enterprise SaaS implementations run late", 4, True)
    queued = await _studio(db_session)
    assert len(queued) == 1 and queued[0].status == "queued" and queued[0].workflow_id == "6b0fc3138f053a402a30c440"
    assert queued[0].request == {"run_type": "tsia_research", "content_run_id": str(run.id), "topic": "Why enterprise SaaS implementations run late"}
    assert ((await load_settings(db_session)).event_sweeps or {})[tsia.USAGE_KEY] == {"day": trending.day_of(NOW), "runs": 1}
    with pytest.raises(Conflict) as again:
        await tsia.start(db_session, run, None, NOW + timedelta(minutes=5))
    assert "already running" in str(again.value)


async def test_it_is_refused_when_not_switched_on_without_a_topic_for_a_started_slot_and_over_the_daily_limit(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    with pytest.raises(Unprocessable) as off:
        await tsia.start(db_session, run, None, NOW)
    assert "not switched on" in str(off.value)
    await _on(db_session, enabled=False)
    with pytest.raises(Unprocessable):
        await tsia.start(db_session, run, None, NOW)  # the slot exists but is off
    await _on(db_session)
    brief = dict(run.brief)
    run.brief = {**brief, "topic": ""}
    with pytest.raises(Unprocessable) as blank:
        await tsia.start(db_session, run, "  ", NOW)
    assert "Type a topic" in str(blank.value)
    run.brief = brief
    settings = await load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), tsia.USAGE_KEY: {"day": trending.day_of(NOW), "runs": 5}}
    with pytest.raises(Conflict) as spent:
        await tsia.start(db_session, run, None, NOW)
    assert "limit of 5" in str(spent.value)
    settings.event_sweeps = {}
    run.slot_state = "triggered"
    with pytest.raises(Conflict):
        await tsia.start(db_session, run, None, NOW)


async def test_the_dispatcher_sends_the_topic_the_one_site_and_the_reply_shape(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    await tsia.start(db_session, run, "AI in professional services", NOW)
    studio = (await _studio(db_session))[0]
    payload = await studio_runs._payload_for(db_session, studio, NOW)  # noqa: SLF001 - what the tick builds for this slot
    assert payload["topic"] == "AI in professional services" and payload["domains"] == ["tsia.com"] and "findings" in payload["reply_with_json_only"] and payload["nothing_is_sent"] is True
    studio.request = {**studio.request, "topic": ""}
    with pytest.raises(StudioError):
        await tsia_slot.build(db_session, studio, NOW)


async def test_the_answer_lands_on_the_slot_once_and_a_run_again_keeps_what_the_author_dropped_off_the_list(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    await tsia.start(db_session, run, None, NOW)
    studio = (await _studio(db_session))[0]
    await tsia_slot.finish(db_session, studio, status="succeeded", output=ANSWER, error=None, now=NOW)
    await tsia_slot.finish(db_session, studio, status="succeeded", output={"findings": []}, error=None, now=NOW)  # a second delivery changes nothing
    shown = await tsia.view(db_session, run, NOW)
    assert shown.state == "done" and [i.title for i in shown.items] == ["AI in professional services", "Services margins"] and len(shown.ideas) == 2 and studio.status == "succeeded" and studio.ingested_at is not None


async def test_a_failed_empty_or_unstarted_run_is_said_on_the_slot_in_plain_words(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    await tsia.start(db_session, run, None, NOW)
    studio = (await _studio(db_session))[0]
    await tsia_slot.finish(db_session, studio, status="succeeded", output={"findings": [{"title": "Off site", "url": "https://gartner.com/x"}]}, error=None, now=NOW)
    shown = await tsia.view(db_session, run, NOW)
    assert shown.state == "failed" and "no public tsia.com page" in (shown.note or "") and shown.items == []
    await tsia.start(db_session, run, None, NOW + timedelta(hours=2))
    second = (await _studio(db_session))[1]
    await tsia_slot.note_failure(db_session, second, NOW)
    assert "couldn't start" in ((await tsia.view(db_session, run, NOW)).note or "")


async def test_a_running_slot_with_no_run_behind_it_is_not_left_waiting(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    await tsia.start(db_session, run, None, NOW)
    (await _studio(db_session))[0].status = "failed"
    shown = await tsia.view(db_session, run, NOW)
    assert shown.state == "failed" and "did not come back" in (shown.note or "")


async def test_only_the_kept_findings_reach_the_writer_with_their_tsia_links_and_statistics_as_stated(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _on(db_session)
    await tsia.start(db_session, run, None, NOW)
    await tsia_slot.finish(db_session, (await _studio(db_session))[0], status="succeeded", output=ANSWER, error=None, now=NOW)
    assert len(tsia.items(run)) == 2
    await tsia.keep(db_session, run, ["https://www.tsia.com/blog/ai-in-ps", "https://gartner.com/never-added"], NOW)  # a page that was never found cannot be added
    items = tsia.items(run)
    assert [(i["title"], i["url"], i["source"]) for i in items] == [("AI in professional services", "https://www.tsia.com/blog/ai-in-ps", "TSIA research")]
    assert "Statistic as TSIA states it: 41% of firms pilot AI." in items[0]["summary"]
    got = await research_inputs.for_run(db_session, run, None, "article")
    assert any(i["url"] == "https://www.tsia.com/blog/ai-in-ps" and i["source"] == "TSIA research" for i in got["research"]) and not any(i["url"] == "https://tsia.com/research/margins" for i in got["research"])
    run.slot_state = "triggered"
    with pytest.raises(Conflict):
        await tsia.keep(db_session, run, [], NOW)
