"""X-9's seam (content_sequences/backlog.py) filled by the Marketing backlog (X-8, marketing_backlog/seam.py): the next Accepted idea, the Accepted count, mark_used, and both sides tolerant of the other missing."""
from __future__ import annotations

import importlib
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content import site_fix
from gtm.modules.content_sequences import backlog, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.marketing_backlog import seam, theme
from gtm.modules.marketing_backlog.models import BacklogEventRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup, _the_run
from tests.gtm.test_gtm_marketing_backlog import agent_item, make_channel, marketer

STEPS = [{"kind": "theme_request", "offset_days": 0}, {"kind": "review", "offset_days": 2}]
CHANNEL = "LinkedIn company page"
PROGRAM = "abm-test"


async def _accept(session, item, when=None):
    item.status, item.accepted_at = "accepted", when or utc_now_naive()


async def _plan_channel(session, owner, **over):
    """A plan channel the sequence _setup makes belongs to: its motion carries the program the sequence names."""
    channel = await make_channel(session, owner=owner, name=CHANNEL)
    motion = await session.get(MotionRecord, channel.motion_id)
    motion.program_value = PROGRAM
    for key, value in over.items():
        setattr(channel, key, value)
    await session.flush()
    return channel


async def test_the_seam_offers_the_oldest_accepted_idea_and_counts_only_ideas_a_run_may_take(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    other = await make_channel(db_session, owner=owner, name="Other channel")
    now = utc_now_naive()
    newer, older, waiting, suggested = [await agent_item(db_session, channel, title=t) for t in ("Newer", "Older", "Waiting for approval", "Only suggested")]
    await agent_item(db_session, other, title="Another channel's", status="accepted")
    await _accept(db_session, newer, now)
    await _accept(db_session, older, now.replace(year=now.year - 1))
    await _accept(db_session, waiting, now.replace(year=now.year - 2))
    waiting.awaiting_approval = True
    await db_session.commit()

    first = await backlog.next_item(db_session, channel)  # through M4's file: it finds the backlog's side by name
    assert (first.id, first.theme) == (older.id, "Older") and "From the backlog: Older" in first.notes
    assert await seam.accepted_count(db_session, channel) == 2 and await seam.accepted_count(db_session, other) == 1
    assert await backlog.next_item(db_session, None) is None
    assert suggested.status == "suggested"


async def test_a_run_started_through_the_seam_schedules_the_idea_with_its_run_and_the_theme_task_says_so(api, db_session, monkeypatch):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    await db_session.execute(text("UPDATE content_sequences SET program = :p WHERE id = :id"), {"p": PROGRAM, "id": sid})
    channel = await _plan_channel(db_session, owner)
    idea = await agent_item(db_session, channel, title="Seam idea", why_now="Searches are rising")
    await _accept(db_session, idea)
    await db_session.commit()

    async def never(*args, **kwargs):
        return None

    monkeypatch.setattr(theme, "take_next", never)  # the older hand-off finds nothing: the theme must come from the seam
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = await _the_run(api, mine, sid)
    assert run["theme"] == "Seam idea" and "Why now: Searches are rising" in run["notes"]
    await db_session.refresh(idea)
    assert (idea.status, str(idea.sequence_id), str(idea.run_id)) == ("scheduled", sid, run["id"])
    assert [e.kind for e in (await db_session.scalars(select(BacklogEventRecord).where(BacklogEventRecord.item_id == idea.id))).all()] == ["scheduled", "linked"]  # and it records its piece as soon as the run has one (B3), not at the next daily sweep
    assert idea.piece_id is not None
    described = (await db_session.scalars(select(tasks.c.description).where(tasks.c.title.like("Give the theme for%")))).all()
    assert len(described) == 1 and "pre-filled from the backlog" in described[0]
    await db_session.refresh(idea)
    assert idea.status == "scheduled"  # a second pass for the same period makes no second run and takes nothing more


async def test_mark_used_does_nothing_when_the_idea_was_taken_first(api, db_session):
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    channel = await _plan_channel(db_session, owner)
    idea = await agent_item(db_session, channel, title="Taken twice?")
    await _accept(db_session, idea)
    await db_session.commit()
    offered = await seam.next_item(db_session, channel)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1  # the run takes it (through the older hand-off: this sequence has no program)
    run_row = (await db_session.scalars(select(ContentRunRecord))).one()
    await db_session.refresh(idea)
    taken_by = (idea.status, idea.run_id)
    assert taken_by[0] == "scheduled"
    await seam.mark_used(db_session, offered, run_row)  # whoever comes second changes nothing
    await db_session.refresh(idea)
    assert (idea.status, idea.run_id) == taken_by
    assert len((await db_session.scalars(select(BacklogEventRecord).where(BacklogEventRecord.item_id == idea.id))).all()) == 1


async def test_with_the_backlog_module_missing_or_failing_the_seam_answers_none_and_the_sweep_goes_on(api, db_session, monkeypatch):
    owner, _ = await marketer(db_session)
    channel = await _plan_channel(db_session, owner, target_count=1, target_per="once")
    await _accept(db_session, await agent_item(db_session, channel, title="There"))
    await db_session.commit()
    real = importlib.import_module

    def missing(name, *a, **k):
        if name == backlog.SEAM:
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(backlog.importlib, "import_module", missing)
    assert await backlog.next_item(db_session, channel) is None
    monkeypatch.setattr(backlog.importlib, "import_module", real)

    async def boom(*args):
        raise RuntimeError("seam broke")

    monkeypatch.setattr(seam, "next_item", boom)
    assert await backlog.next_item(db_session, channel) is None
    assert (await db_session.execute(text("SELECT 1"))).scalar() == 1  # the session is still usable after the failure


async def _switch(db_session, on: bool):
    from gtm.modules.sourcing.settings import load as load_settings

    settings = await load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), seam.FOLLOW_KEY: {"on": on}}
    await db_session.commit()


async def test_with_the_switch_off_no_running_low_task_opens(api, db_session):
    owner, _ = await marketer(db_session)
    await _plan_channel(db_session, owner, target_count=1, target_per="once")
    await db_session.commit()
    assert await backlog.accepted_count(db_session, await db_session.scalar(select(ChannelRecord))) is None  # default OFF
    assert await backlog.check_low(db_session, datetime(2026, 11, 17, 9, 0)) == 0
    await db_session.commit()
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'content_backlog_low'"))).scalar() == 0


async def test_the_running_low_task_follows_the_real_accepted_count(api, db_session):
    await _switch(db_session, True)
    owner, _ = await marketer(db_session)
    channel = await _plan_channel(db_session, owner, target_count=1, target_per="once")  # a once target needs one idea waiting
    await db_session.commit()
    stamp = datetime(2026, 11, 17, 9, 0)
    assert await backlog.check_low(db_session, stamp) == 1 and await backlog.check_low(db_session, stamp) == 0  # none accepted: one task, not one per pass
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE source = 'content_backlog_low'"))).scalar() == "open"
    await _accept(db_session, await agent_item(db_session, channel, title="Enough now"))
    await db_session.commit()
    await backlog.check_low(db_session, stamp)
    await db_session.commit()
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE source = 'content_backlog_low'"))).scalar() == "completed"


async def test_the_daily_runner_still_closes_website_fixes_through_site_fix_sweep_closed(api, db_session, monkeypatch):
    _, _, _, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)  # the daily runner is switched on
    calls: list[int] = []

    async def recorder(session):
        calls.append(1)
        return 0

    monkeypatch.setattr(site_fix, "sweep_closed", recorder)
    await runner.sweep(db_session, date(2026, 11, 18))
    assert calls == [1]  # A4-3: the runner must keep calling it (a branch once dropped the call and no test noticed)
