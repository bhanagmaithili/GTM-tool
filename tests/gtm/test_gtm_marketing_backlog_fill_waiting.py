"""Pillar pages P1: accepting an idea fills a run that is already waiting for its theme (behind a switch, OFF by default)."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select, text

from gtm.modules.content_sequences import runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.marketing_backlog import fill_waiting
from gtm.modules.marketing_backlog.models import BacklogItemRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup
from tests.gtm.test_gtm_marketing_backlog import URL, agent_item
from tests.gtm.test_gtm_marketing_backlog_seam import PROGRAM, STEPS, _plan_channel

THEME_TASKS = "SELECT status FROM tasks WHERE title LIKE 'Give the theme for%' ORDER BY created_at"


async def _switch(db_session, on: bool):
    settings = await load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), fill_waiting.SWITCH_KEY: {"on": on}}
    await db_session.commit()


async def _waiting_run(api, db_session, *, switch: bool, when=date(2026, 11, 18)):
    """An approved sequence with a theme step, its run made while nothing was Accepted (so it waits for a theme), and the plan channel it belongs to."""
    sid, owner, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    await db_session.execute(text("UPDATE content_sequences SET program = :p WHERE id = :id"), {"p": PROGRAM, "id": sid})
    channel = await _plan_channel(db_session, owner)
    await _switch(db_session, switch)
    assert await runner.sweep(db_session, when) == 1
    return sid, owner, mine, channel


async def _runs(db_session):
    return (await db_session.scalars(select(ContentRunRecord).order_by(ContentRunRecord.period_start))).all()


async def test_with_the_switch_off_accepting_an_idea_leaves_a_waiting_run_alone(api, db_session):
    _, _, mine, channel = await _waiting_run(api, db_session, switch=False)
    idea = await agent_item(db_session, channel, title="Off idea")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    assert [r.theme for r in await _runs(db_session)] == [None]
    await db_session.refresh(idea)
    assert idea.status == "accepted"
    assert (await db_session.execute(text(THEME_TASKS))).scalars().all() == ["open"]


async def test_with_the_switch_on_accepting_an_idea_gives_the_waiting_run_its_theme_and_closes_the_task(api, db_session):
    _, _, mine, channel = await _waiting_run(api, db_session, switch=True)
    idea = await agent_item(db_session, channel, title="Pillar: implementation automation", why_now="Searches are rising")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    run = (await _runs(db_session))[0]
    assert run.theme == "Pillar: implementation automation" and "Why now: Searches are rising" in run.notes
    await db_session.refresh(idea)
    assert (idea.status, idea.run_id) == ("scheduled", run.id)
    assert (await db_session.execute(text(THEME_TASKS))).scalars().all() == ["completed"]
    again = await fill_waiting.fill(db_session, run.created_at)  # idempotent: nothing is left to fill
    assert again == 0


async def test_a_run_with_a_typed_theme_is_never_touched(api, db_session):
    _, _, mine, channel = await _waiting_run(api, db_session, switch=True)
    run = (await _runs(db_session))[0]
    run.theme = "Typed by a person"
    idea = await agent_item(db_session, channel, title="Would be taken")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    await db_session.refresh(run)
    await db_session.refresh(idea)
    assert (run.theme, idea.status) == ("Typed by a person", "accepted")


async def test_two_accepts_fill_two_waiting_runs_oldest_period_first_and_the_daily_sweep_fills_too(api, db_session):
    sid, _, mine, channel = await _waiting_run(api, db_session, switch=True)
    assert await runner.sweep(db_session, date(2026, 11, 25)) == 1  # a second period's run, also waiting
    first = await agent_item(db_session, channel, title="First idea")
    second = await agent_item(db_session, channel, title="Second idea")
    third = await agent_item(db_session, channel, title="Third idea")
    await db_session.commit()
    for idea in (first, second):
        assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    assert [r.theme for r in await _runs(db_session)] == ["First idea", "Second idea"]
    third.status = "accepted"  # accepted by some other path; with no run waiting, the sweep takes nothing
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 25))
    await db_session.refresh(third)
    assert third.status == "accepted"
    assert (await db_session.execute(text(THEME_TASKS))).scalars().all() == ["completed", "completed"]
    assert sid  # the sequence is the same one for both runs


async def test_the_daily_sweep_fills_a_waiting_run_when_an_idea_became_accepted_without_the_page(api, db_session):
    _, _, _, channel = await _waiting_run(api, db_session, switch=True)
    idea = await agent_item(db_session, channel, title="Accepted elsewhere")
    idea.status = "accepted"
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    assert (await _runs(db_session))[0].theme == "Accepted elsewhere"
    await db_session.refresh(idea)
    assert idea.status == "scheduled"


async def test_adding_your_own_idea_fills_a_waiting_run_too(api, db_session):
    _, _, mine, channel = await _waiting_run(api, db_session, switch=True)
    made = await api.post(f"{URL}/items", headers=mine, json={"channel_id": str(channel.id), "title": "Harika's own pillar page"})
    assert made.status_code == 201, made.text
    assert (await _runs(db_session))[0].theme == "Harika's own pillar page"
    assert made.json()["status"] in ("accepted", "scheduled")


async def test_filling_stays_marketing_only(api, db_session):
    _, _, _, channel = await _waiting_run(api, db_session, switch=True)
    idea = await agent_item(db_session, channel, title="Closed to others")
    await db_session.commit()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.post(f"{URL}/items/{idea.id}/accept", headers=headers), await api.post(f"{URL}/items", headers=headers, json={"channel_id": str(channel.id), "title": "Sneaky"})]
            assert [c.status_code for c in calls] == [403, 403], (role, headers.get(workspace.HEADER))
    assert (await _runs(db_session))[0].theme is None
    assert (await db_session.scalar(select(BacklogItemRecord.status).where(BacklogItemRecord.id == idea.id))) == "suggested"


async def _waiting_agent_run(api, db_session):
    """An approved sequence whose pipeline agent drafts (with a "Give the theme" step), its run made while nothing was Accepted: the agent waits for a theme. The switch stays OFF."""
    from tests.gtm.test_gtm_content_sequence_agent import STEPS as AGENT_STEPS
    from tests.gtm.test_gtm_content_sequence_agent import _slots

    sid, owner, mine, _, admin = await _setup(api, db_session, AGENT_STEPS)
    await _slots(db_session)
    await _on(api, admin)
    await db_session.execute(text("UPDATE content_sequences SET program = :p WHERE id = :id"), {"p": PROGRAM, "id": sid})
    channel = await _plan_channel(db_session, owner)
    await _switch(db_session, False)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = (await _runs(db_session))[0]
    assert run.agent_state == "waiting" and run.theme is None
    return mine, channel


async def test_an_idea_accepted_after_the_period_started_gives_a_waiting_agent_run_its_theme_at_once_switch_off(api, db_session):
    mine, channel = await _waiting_agent_run(api, db_session)
    idea = await agent_item(db_session, channel, title="Founder: why we built it")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    run = (await _runs(db_session))[0]
    assert run.theme == "Founder: why we built it" and run.agent_state == "waiting" and "came from the backlog" in run.agent_message
    assert (await db_session.execute(text(THEME_TASKS))).scalars().all() == ["completed"]
    await db_session.refresh(idea)
    assert idea.status == "scheduled"


async def test_the_daily_sweep_gives_a_waiting_agent_run_the_oldest_accepted_idea_and_never_overwrites_a_typed_theme(api, db_session):
    mine, channel = await _waiting_agent_run(api, db_session)
    older = await agent_item(db_session, channel, title="Older idea")
    newer = await agent_item(db_session, channel, title="Newer idea")
    from gtm.platform.types import utc_now_naive  # noqa: PLC0415

    older.status, older.accepted_at = "accepted", utc_now_naive().replace(year=2026, month=11, day=1)
    newer.status, newer.accepted_at = "accepted", utc_now_naive()
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    run = (await _runs(db_session))[0]
    assert run.theme == "Older idea"
    other = (await _runs(db_session))[0]
    other.theme = "Typed by a person"
    await db_session.commit()
    await runner.sweep(db_session, date(2026, 11, 18))
    assert (await _runs(db_session))[0].theme == "Typed by a person"
