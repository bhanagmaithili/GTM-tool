"""Research that starts by itself: a slot with no topic asks about its channel, a second run on a busy channel waits instead of failing, and the daily catch-up starts the research that never ran or failed (a few tries, one per channel, only while the setting is ON and a real agent call is allowed)."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.content_plan import research_agent, slots
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences import agent, agent_spend
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Conflict
from tests.gtm.test_gtm_content_named_agent_routing import NOW
from tests.gtm.test_gtm_research_v2 import _slot


async def _auto(session, on=True, cap=1000):
    settings = await agent.load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), research_agent.KEY: on, agent_spend.KEY: {"daily_usd": cap, "estimate_usd": 0.5}}
    await session.flush()


async def _queued(session):
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["stage"].astext == "research"))).all())


async def test_a_slot_with_no_topic_asks_about_the_channel_instead_of_refusing(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    run.brief = {k: v for k, v in run.brief.items() if k not in ("topic", "reader")}
    await research_agent.start(db_session, run, NOW, person=True)
    studio = (await _queued(db_session))[-1]
    payload = await agent.build(db_session, studio, NOW)
    assert payload["brief"]["topic"] == "Be found by implementation leaders"  # the channel's "What it is for"


async def _second_slot(session, first):
    other = Run(id=uuid.uuid4(), sequence_id=None, channel_key=first.channel_key, slot_state="to_plan", period_start=first.period_start, publish_on=first.publish_on + timedelta(days=1), brief={"topic": "Another topic"})
    session.add(other)
    await session.flush()
    await slots.repair_steps(session, other)
    return other


async def test_a_second_start_on_a_busy_channel_waits_for_a_person_it_says_so_and_for_the_sweep_it_changes_nothing(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    other = await _second_slot(db_session, run)
    assert await research_agent.start(db_session, run, NOW, person=True) is None  # queued: the channel is now taken
    try:
        await research_agent.start(db_session, other, NOW, person=True)
        raise AssertionError("a person should be told the channel is busy")
    except Conflict as why:
        assert "already in progress on this channel" in str(why)
    assert "already in progress" in (await research_agent.start(db_session, other, NOW, person=False))
    assert len(await _queued(db_session)) == 1 and "research" not in (other.brief or {})  # nothing queued, nothing marked failed


async def test_the_catch_up_starts_a_slot_that_never_had_research_or_failed_and_counts_the_try(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _auto(db_session)
    assert await research_agent.catch_up(db_session, NOW) == 1
    assert run.brief["research"]["state"] == "running" and run.brief["research"]["tries"] == 1
    assert await research_agent.catch_up(db_session, NOW) == 0  # running now: not started again, and the channel is busy
    run.brief = {**run.brief, "research": {"state": "failed", "reason": "Research did not finish: no topic.", "tries": 1}}
    for studio in await _queued(db_session):
        studio.status = "failed"
    await db_session.flush()
    assert await research_agent.catch_up(db_session, NOW) == 1 and run.brief["research"]["tries"] == 2


async def test_the_catch_up_stops_after_three_tries_and_when_off_or_when_no_real_agent_call_is_allowed(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    run.brief = {**run.brief, "research": {"state": "failed", "reason": "x", "tries": research_agent.MAX_TRIES}}
    await _auto(db_session)
    assert await research_agent.catch_up(db_session, NOW) == 0  # tried enough
    run.brief = {k: v for k, v in run.brief.items() if k != "research"}
    await _auto(db_session, on=False)
    assert await research_agent.catch_up(db_session, NOW) == 0  # the setting is OFF
    await _auto(db_session, cap=0)
    assert await research_agent.catch_up(db_session, NOW) == 0  # the daily cap is 0: no real agent call is allowed
    assert await _queued(db_session) == []
