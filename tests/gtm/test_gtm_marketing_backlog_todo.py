"""My day as the to-do list (Marketing backlog): one grouped item per channel and kind, self-closing, a deep link to the channel's tab, flood guard, and the guarded auto-ask. All OFF by default."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select

from gtm.modules.marketing_backlog import approval, todo, todo_suggest
from gtm.modules.myday import marketing_items
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_backlog import MARKETING, URL, agent_item, make_channel, marketer
from tests.gtm.test_gtm_marketing_backlog_fill_waiting import _waiting_run
from tests.gtm.test_gtm_marketing_backlog_intel import _slot

NEAR = datetime(2026, 11, 16, 12, 0)  # two days before the waiting run's period (2026-11-18): its theme is due soon
FAR = datetime(2026, 9, 1, 12, 0)


async def _rows(session, kind=None, status=None):
    q = select(tasks.c.title, tasks.c.status, tasks.c.assigned_to_id, tasks.c.action_payload, tasks.c.source_kind, tasks.c.system_key).where(tasks.c.source == todo.SOURCE)
    if kind:
        q = q.where(tasks.c.system_key.like(f"{todo.SOURCE}:{kind}:%"))
    if status:
        q = q.where(tasks.c.status == status)
    return (await session.execute(q.order_by(tasks.c.system_key))).all()


async def my_items(session, user_id, tz, now):
    """My day's read model as the Marketing workspace reads it (the tests call it directly, so the workspace is set by hand)."""
    workspace.scope(session, workspace.MARKETING)
    try:
        return await marketing_items.my_items(session, user_id, tz, now)
    finally:
        workspace.scope(session, workspace.SALES)


async def _admin(session):
    admin = await make_user(session, role="admin")
    return {**bearer(token_for(admin, "admin")), **MARKETING}


async def test_with_the_switch_off_nothing_is_made_and_the_per_idea_approval_task_is_made_as_before(api, db_session):
    owner, mine = await marketer(db_session)
    approver, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    idea = await agent_item(db_session, channel)
    await db_session.commit()
    assert await todo.refresh(db_session, channel.id, NEAR) == {} and await todo.sweep(db_session, NEAR) == {}
    await approval.save(db_session, on=True, approver_id=approver, role=None)
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    assert await _rows(db_session) == []  # no grouped item
    assert (await db_session.scalar(select(func.count()).where(tasks.c.system_key == f"backlog_accept:{idea.id}"))) == 1  # unchanged: the per-idea task


async def test_one_review_item_per_channel_keeps_its_count_links_to_to_review_and_closes_itself(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner, name="Pillar pages (5)")
    first, second = await agent_item(db_session, channel, title="First idea"), await agent_item(db_session, channel, title="Second idea")
    await todo.set_on(db_session, True)
    await db_session.commit()
    assert await todo.refresh(db_session, channel.id, NEAR) == {"made": 1, "same": 2}
    assert await todo.refresh(db_session, channel.id, NEAR) == {"same": 3}  # idempotent: no second row
    (row,) = await _rows(db_session, "review")
    assert (row.title, row.assigned_to_id, row.source_kind) == ("Review 2 new ideas · Pillar pages (5)", owner, "backlog_todo")
    assert row.action_payload["link"] == f"/marketing/backlog?channel={channel.id}&tab=to_review"
    items = await my_items(db_session, owner, "UTC", NEAR)
    assert [(i.title, i.tag, i.link, i.open_as) for i in items] == [("Review 2 new ideas · Pillar pages (5)", "planning", row.action_payload["link"], "task")]
    assert (await api.post(f"{URL}/items/{first.id}/accept", headers=mine)).status_code == 200  # the hook keeps the count
    assert [r.title for r in await _rows(db_session, "review")] == ["Review 1 new idea · Pillar pages (5)"]
    assert (await api.post(f"{URL}/items/{second.id}/reject", headers=mine, json={"reason": "Not now"})).status_code == 200
    assert [(r.status) for r in await _rows(db_session, "review")] == ["dismissed"]  # To review is empty: it closes itself
    assert await my_items(db_session, owner, "UTC", NEAR) == []
    await agent_item(db_session, channel, title="Third idea")
    await todo.refresh(db_session, channel.id, NEAR)
    assert sorted(r.status for r in await _rows(db_session, "review")) == ["dismissed", "open"]  # a new idea earns a new item


async def test_a_person_ticking_it_off_is_not_nagged_again_the_same_day(db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    await agent_item(db_session, channel)
    await todo.set_on(db_session, True)
    await todo.refresh(db_session, channel.id, NEAR)
    await db_session.execute(tasks.update().where(tasks.c.source == todo.SOURCE).values(status="completed", completed_at=NEAR, updated_at=NEAR))
    assert await todo.refresh(db_session, channel.id, NEAR + timedelta(hours=2)) == {"skipped": 1, "same": 2}
    assert await todo.refresh(db_session, channel.id, NEAR + timedelta(days=2)) == {"made": 1, "same": 2}


async def test_with_the_approval_step_on_the_owners_count_leaves_out_waiting_ideas_and_one_grouped_approve_item_replaces_the_per_idea_task(api, db_session):
    owner, mine = await marketer(db_session)
    approver, theirs = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner, name="Blog")
    one, two = await agent_item(db_session, channel, title="One"), await agent_item(db_session, channel, title="Two")
    await approval.save(db_session, on=True, approver_id=approver, role=None)
    await todo.set_on(db_session, True)
    await db_session.commit()
    for idea in (one, two):
        assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    assert (await db_session.scalar(select(func.count()).where(tasks.c.system_key.like("backlog_accept:%")))) == 0  # suppressed: the grouped item stands for them
    assert [r.status for r in await _rows(db_session, "review")] == ["dismissed"]  # the owner has nothing left to review: both wait for the approver
    (waiting,) = await _rows(db_session, "approve", "open")
    assert (waiting.title, waiting.assigned_to_id, waiting.action_payload["tab"]) == ("Approve 2 accepted ideas · Blog", approver, "to_review")
    assert [i.title for i in await my_items(db_session, approver, "UTC", NEAR)] == ["Approve 2 accepted ideas · Blog"]
    assert (await api.post(f"{URL}/items/{one.id}/approve", headers=theirs)).status_code == 200
    assert [r.title for r in await _rows(db_session, "approve", "open")] == ["Approve 1 accepted idea · Blog"]
    assert (await api.post(f"{URL}/items/{two.id}/decline", headers=theirs, json={"reason": "Not a fit for this channel"})).status_code == 200
    assert await _rows(db_session, "approve", "open") == []  # closes itself


async def test_a_listed_per_idea_approval_task_is_hidden_from_my_day_while_the_grouped_items_are_on(db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    idea = await agent_item(db_session, channel)
    now = utc_now_naive()
    await approval.save(db_session, on=True, approver_id=owner, role=None)
    await approval._task(db_session, idea, channel, owner, now)  # noqa: SLF001  (an old per-idea task, made before the switch went on)
    assert [i.title for i in await my_items(db_session, owner, "UTC", now)] == [f"Approve a backlog idea: {idea.title}"]
    await todo.set_on(db_session, True)
    assert await my_items(db_session, owner, "UTC", now) == []  # off: listed as before; on: hidden, still open underneath
    assert (await db_session.scalar(select(tasks.c.status).where(tasks.c.system_key == f"backlog_accept:{idea.id}"))) == "open"


async def test_needs_a_theme_is_raised_only_when_nothing_is_up_next_and_the_run_is_near_and_closes_when_an_idea_is_accepted(api, db_session):
    _, owner, mine, channel = await _waiting_run(api, db_session, switch=False)
    await todo.set_on(db_session, True)
    await db_session.commit()
    await todo.refresh(db_session, channel.id, FAR)
    assert await _rows(db_session, "theme") == []  # the run is not near
    await todo.refresh(db_session, channel.id, NEAR)
    (row,) = await _rows(db_session, "theme")
    assert (row.title, row.assigned_to_id, row.status) == (f"{channel.name} needs a theme", owner, "open")
    idea = await agent_item(db_session, channel, title="A theme to take")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{idea.id}/accept", headers=mine)).status_code == 200
    assert [r.status for r in await _rows(db_session, "theme")] == ["dismissed"]  # an idea is Up next


async def test_the_first_sweep_cannot_flood_my_day_with_52_channels_and_a_channel_without_an_owner_gets_only_the_needs_a_person_item(db_session):
    owned = [await make_channel(db_session, owner=(await marketer(db_session))[0], name=f"Owned {n}") for n in range(40)]
    nobody = [await make_channel(db_session, owner=None, name=f"Nobody {n}") for n in range(12)]
    for channel in [*owned, *nobody]:
        await agent_item(db_session, channel, title=f"Idea for {channel.name}")
    await todo.set_on(db_session, True)
    await db_session.commit()
    first = await todo.sweep(db_session, NEAR)
    assert first["made"] == todo.PASS_CAP and first["capped"] == 52 - todo.PASS_CAP  # capped, and the counts say so
    assert (await db_session.scalar(select(func.count()).where(tasks.c.source == todo.SOURCE))) == todo.PASS_CAP
    for _ in range(2):
        await todo.sweep(db_session, NEAR)
    assert (await db_session.scalar(select(func.count()).where(tasks.c.source == todo.SOURCE))) == 52  # one per channel, never two
    assert (await todo.sweep(db_session, NEAR)).get("made", 0) == 0
    loose = [r for r in await _rows(db_session, "review") if r.assigned_to_id is None]
    assert len(loose) == 12 and all(r.action_payload["owner_role"] == "to_assign" for r in loose)  # Needs a person: never guessed from words
    assert all(r.status == "open" for r in await _rows(db_session))
    assert len({r.system_key for r in await _rows(db_session)}) == 52


async def test_a_parked_channel_and_a_channel_that_only_points_at_another_motion_get_nothing(db_session):
    owner, _ = await marketer(db_session)
    parked = await make_channel(db_session, owner=owner, name="Parked")
    parked.state = "parked"
    await agent_item(db_session, parked)
    await todo.set_on(db_session, True)
    await db_session.commit()
    assert await todo.sweep(db_session, NEAR) == {"same": 3}
    assert await _rows(db_session) == []


async def test_the_switches_are_admin_only_off_by_default_and_show_the_dry_count_before_anything_is_asked(api, db_session):
    _, mine = await marketer(db_session)
    admin = await _admin(db_session)
    assert (await api.get(f"{URL}/todo-settings", headers=mine)).status_code == 403
    assert (await api.put(f"{URL}/todo-settings", headers=mine, json={"todo_on": True})).status_code == 403
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        await db_session.commit()
        assert (await api.get(f"{URL}/todo-settings", headers={**bearer(token_for(user, role)), **MARKETING})).status_code == 403
    off = (await api.get(f"{URL}/todo-settings", headers=admin)).json()
    assert (off["todo_on"], off["auto_suggest_on"], off["slot_ready"], off["would_ask"], off["would_ask_channels"]) == (False, False, False, 0, [])
    saved = (await api.put(f"{URL}/todo-settings", headers=admin, json={"todo_on": True})).json()
    assert (saved["todo_on"], saved["auto_suggest_on"]) == (True, False)  # one toggle for the tasks; the spending switch is separate and stays off


async def _near_channel(api, db_session):
    _, owner, mine, channel = await _waiting_run(api, db_session, switch=False)
    await db_session.commit()
    return owner, mine, channel


async def test_the_auto_ask_does_nothing_with_its_switch_off_or_the_slot_off_and_the_dry_count_shows_what_it_would_ask(api, db_session):
    _, _, channel = await _near_channel(api, db_session)
    assert await todo_suggest.would_ask(db_session, NEAR) == [channel.name]  # a look spends nothing
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0, "reason": "switch off"}
    await todo_suggest.set_on(db_session, True)
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0, "reason": "slot off"}
    await _slot(db_session, ready=False)
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0, "reason": "slot off"}
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_the_auto_ask_asks_once_per_channel_and_period_and_never_with_ideas_waiting_or_a_run_in_flight_or_within_six_days(api, db_session):
    _, _, channel = await _near_channel(api, db_session)
    await todo_suggest.set_on(db_session, True)
    await _slot(db_session, ready=True)
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 1}
    (run,) = (await db_session.scalars(select(StudioRunRecord))).all()
    assert run.request["channel_id"] == str(channel.id) and run.request["auto_key"].startswith(f"auto:{channel.id}:")
    assert run.started_by_id is None and run.status == "queued"
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0}  # in flight; repeating the pass asks nothing
    run.status, run.queued_at = "succeeded", NEAR - timedelta(days=3)
    await db_session.flush()
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0}  # asked within 6 days, and this period was already asked (the key)
    run.request = {k: v for k, v in run.request.items() if k != "auto_key"}  # an older plain run: only the 6-day rule is left
    await db_session.flush()
    assert await todo_suggest.would_ask(db_session, NEAR) == [] and await todo_suggest.would_ask(db_session, NEAR + timedelta(days=4)) == [channel.name]
    await agent_item(db_session, channel, title="Waiting idea")
    assert await todo_suggest.would_ask(db_session, NEAR + timedelta(days=4)) == []  # an idea To review: nothing to ask for


async def test_the_auto_ask_is_capped_per_pass_and_per_day(db_session, monkeypatch):
    channels = [await make_channel(db_session, owner=(await marketer(db_session))[0], name=f"Ch {n}") for n in range(12)]
    await todo_suggest.set_on(db_session, True)
    await _slot(db_session, ready=True)

    async def fake(session, now):  # noqa: ANN001, ANN202
        return [(c, f"auto:{c.id}:k") for c in channels if await todo_suggest._recently_asked(session, c, now, f"auto:{c.id}:k") is False]  # noqa: SLF001

    monkeypatch.setattr(todo_suggest, "candidates", fake)
    assert await todo_suggest.run(db_session, NEAR) == {"asked": todo_suggest.AUTO_PASS_CAP}
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 5}
    assert await todo_suggest.run(db_session, NEAR) == {"asked": 0}  # the day's cap (10) is reached, though two channels are still due
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == todo_suggest.AUTO_DAY_CAP
