"""A pipeline Draft step with no theme waits for one instead of drafting blind (found 18 Nov on 'Pillar pages (5)'); the program 'A Be found' finds the motion whose program_value is 'be-found'; names sent to Studio lose '(5)'."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content_sequences import agent, plain_names, runner
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord
from gtm.modules.marketing_backlog import theme
from gtm.modules.marketing_plan import target
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run
from tests.gtm.test_gtm_marketing_backlog import agent_item

STEPS = [{"kind": "agent", "label": "Draft", "offset_days": 0, "agent": "pipeline"}, {"kind": "review", "offset_days": 2}]
NAME = "Pillar pages (5)"
DAY = date(2026, 11, 18)


async def _pillar(session, owner, name=NAME):
    """The production shape: the motion's program_value is its key, the sequence's program is the label 'A Be found'."""
    motion = MotionRecord(key="be-found", letter="A", name="Be found", program_value="be-found")
    session.add(motion)
    await session.flush()
    channel = ChannelRecord(motion_id=motion.id, name=name, owner_user_id=owner)
    session.add(channel)
    await session.flush()
    return channel


async def _sequence(api, db_session, steps=STEPS):
    sid, owner, mine, _, admin = await _setup(api, db_session, steps)
    await db_session.execute(text("UPDATE content_sequences SET program = 'A Be found', channel = :c, name = :c WHERE id = :id"), {"c": NAME, "id": sid})
    channel = await _pillar(db_session, owner)
    await _slots(db_session)
    await _on(api, admin)
    await db_session.commit()
    return sid, mine, channel


async def test_the_program_label_and_the_channel_count_find_the_plan_channel(db_session):
    channel = await _pillar(db_session, None)
    for program, name in (("A Be found", NAME), ("Be found", "pillar  pages (5)"), ("be-found", NAME), ("a be found", "Pillar pages")):
        found = await target.of_channel(db_session, program, name)
        assert found is not None and found.id == channel.id, (program, name)
    assert await target.of_channel(db_session, "A Be there", NAME) is None and await target.of_channel(db_session, "A Be found", "Blog") is None


async def test_a_renamed_plan_channel_still_matches_the_sequences_old_text_both_ways(db_session):
    """Production, 18 Nov 05:41 IST: the plan channel became 'Pillar Pages'; the sequences still say 'Pillar pages (5)' and 'A Be found'; the motion's program_value is 'be-found'."""
    channel = await _pillar(db_session, None, name="Pillar Pages")
    for name in ("Pillar pages (5)", "pillar  pages", "Pillar Pages (5 new)"):
        assert (await target.of_channel(db_session, "A Be found", name)).id == channel.id, name
        assert (await theme.channel_for(db_session, name, "A Be found")).id == channel.id, name
    assert await target.of_channel(db_session, "A Be there", "Pillar pages (5)") is None


def test_a_trailing_count_or_note_is_dropped_from_names_sent_to_studio():
    assert [plain_names.plain(t) for t in ("Pillar pages (5)", "Comparison pages (5 new)", "Pillar pages (2026-11-18)", "(draft)", None)] == ["Pillar pages", "Comparison pages", "Pillar pages", "(draft)", None]


async def test_an_empty_theme_waits_and_the_next_sweep_takes_the_top_accepted_idea_then_drafts(api, db_session):
    sid, mine, channel = await _sequence(api, db_session)
    assert await runner.sweep(db_session, DAY) == 1
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "waiting" and "Waiting for a theme" in run["agent_message"] and not run["theme"]
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing drafted blind
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).status_code == 409
    older, newer = await agent_item(db_session, channel, title="Older idea"), await agent_item(db_session, channel, title="Newer idea")
    now = utc_now_naive()
    older.status, older.accepted_at, newer.status, newer.accepted_at = "accepted", now.replace(year=now.year - 1), "accepted", now
    await db_session.commit()
    assert await runner.sweep(db_session, DAY) == 0
    run = await _the_run(api, mine, sid)
    assert run["theme"] == "Older idea" and run["agent_state"] == "queued"
    await db_session.refresh(older)
    await db_session.refresh(newer)
    assert (older.status, newer.status) == ("scheduled", "accepted")
    payload = await agent.build(db_session, (await db_session.scalars(select(StudioRunRecord))).one(), datetime(2026, 11, 18))
    assert payload["theme"] == "Older idea" and payload["sequence"]["channel"] == "Pillar pages" and payload["request"]["channel"] == "Pillar pages" and "(5)" not in payload["request"]["title"]


async def test_a_theme_that_is_already_there_drafts_as_before_and_a_typed_theme_is_never_replaced(api, db_session):
    sid, mine, channel = await _sequence(api, db_session)
    await runner.sweep(db_session, DAY)
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Typed theme"})
    idea = await agent_item(db_session, channel, title="Accepted idea")
    idea.status, idea.accepted_at = "accepted", utc_now_naive()
    await db_session.commit()
    await runner.sweep(db_session, DAY)
    run = await _the_run(api, mine, sid)
    assert run["theme"] == "Typed theme" and run["agent_state"] == "queued"
    await db_session.refresh(idea)
    assert idea.status == "accepted"


async def test_a_failed_run_is_retried_once_its_theme_is_filled_and_keeps_its_piece(api, db_session):
    sid, mine, _ = await _sequence(api, db_session)
    await runner.sweep(db_session, DAY)
    run = await _the_run(api, mine, sid)
    await db_session.execute(text("UPDATE content_sequence_runs SET agent_state = 'failed', agent_message = 'blind draft failed' WHERE id = :id"), {"id": uuid.UUID(run["id"])})
    await db_session.commit()
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).status_code == 409  # still no theme: waits again, nothing queued
    assert (await _the_run(api, mine, sid))["agent_state"] == "waiting"
    assert (await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Real theme"})).status_code == 200
    retried = await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    assert retried.status_code == 200 and retried.json()["agent_state"] == "queued"
    assert (await _the_run(api, mine, sid)).get("piece_id") == run.get("piece_id")


async def test_the_sequence_agent_still_starts_without_a_theme_and_a_landed_draft_closes_the_failure_task(api, db_session):
    sid, mine, _ = await _sequence(api, db_session, [{"kind": "agent", "offset_days": 0, "agent": "sequence_run"}])
    await runner.sweep(db_session, DAY)
    shown = await _the_run(api, mine, sid)
    assert shown["agent_state"] == "queued"  # it researches its own topics: no theme needed
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    run = await db_session.get(ContentRunRecord, uuid.UUID(shown["id"]))
    seq = await db_session.get(ContentSequenceRecord, run.sequence_id)
    now = utc_now_naive()
    keyed = tasks.c.system_key.like(f"content_run:{run.id}:%")
    await agent.finish_draft(db_session, studio, status="failed", output=None, error="no topics", now=now, run=run, seq=seq)
    assert (await db_session.scalars(select(tasks.c.status).where(keyed))).all() == ["open"]
    await agent.finish_draft(db_session, studio, status="succeeded", output={"body": "Hello"}, error=None, now=now, run=run, seq=seq)
    assert run.agent_state == "drafted"
    assert (await db_session.scalars(select(tasks.c.status).where(keyed))).all() == ["completed"]
