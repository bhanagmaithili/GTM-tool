"""My day's Choose-the-theme block: Take action's task is the theme task, the block reads the channel's top Up next ideas, and 'Use this theme and start the draft' is refused unless the person confirmed the
paid Studio run. Studio is never called: a run is only queued (a StudioRunRecord), exactly like the existing /draft."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select

from gtm.modules.content_sequences import runner
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_backlog import service as backlog_service
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup, _slots, _the_run
from tests.gtm.test_gtm_marketing_backlog import make_channel

BASE = "/api/v2/content-sequences"


async def _waiting(api, db_session, with_ideas=3):
    sid, owner, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))  # the run exists with no theme: the ideas come after, so nothing is pre-filled
    channel = await make_channel(db_session, owner=owner, name="LinkedIn company page")
    ideas = []
    for n in range(with_ideas):
        title = f"Idea number {n + 1}"
        item = Item(id=uuid.uuid4(), channel_id=channel.id, title=title, dedupe_key=backlog_service.normalise(title), source="person", status="accepted", accepted_at=utc_now_naive().replace(microsecond=n), created_at=utc_now_naive(), updated_at=utc_now_naive())
        db_session.add(item)
        ideas.append(item)
    await db_session.commit()
    run = await _the_run(api, mine, sid)
    task_id = await db_session.scalar(select(tasks.c.id).where(tasks.c.system_key.like(f"content_run:{run['id']}:%")))
    return sid, mine, theirs, admin, run, task_id, ideas


async def test_take_action_opens_the_theme_task_and_the_block_lists_the_top_ideas_rank_one_first(api, db_session):
    sid, mine, _, _, run, task_id, ideas = await _waiting(api, db_session, with_ideas=7)
    rows = (await api.get(f"{BASE}/rows", headers=mine)).json()["rows"]
    action = next(r for r in rows if r["id"] == sid)["action"]
    assert action["target"] == "task" and action["task_id"] == str(task_id)  # the link Take action builds IS the theme task
    view = (await api.get(f"{BASE}/theme-tasks/{task_id}", headers=mine)).json()
    assert view["applies"] and view["run_id"] == run["id"] and view["channel_name"] == "LinkedIn company page" and view["can_act"] and view["task_open"]
    assert [i["title"] for i in view["ideas"]] == [f"Idea number {n}" for n in range(1, 6)] and [i["rank"] for i in view["ideas"]] == [1, 2, 3, 4, 5]
    assert view["backlog_path"] == "/marketing/backlog?channel=LinkedIn%20company%20page"
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # reading it starts nothing


async def test_a_task_made_before_the_block_existed_still_resolves_and_other_tasks_do_not_apply(api, db_session):
    _, mine, _, _, _, task_id, _ = await _waiting(api, db_session)
    payload = await db_session.scalar(select(tasks.c.action_payload).where(tasks.c.id == task_id))
    assert payload["theme"]["channel_name"] == "LinkedIn company page" and payload["theme"]["period"] == "2026-11-16"  # a new theme task carries what the block needs
    await db_session.execute(tasks.update().where(tasks.c.id == task_id).values(action_payload=None))  # an old task has no payload: it resolves from its system_key
    await db_session.commit()
    assert (await api.get(f"{BASE}/theme-tasks/{task_id}", headers=mine)).json()["applies"] is True
    ordinary = uuid.uuid4()
    await db_session.execute(tasks.insert().values(id=ordinary, entity_type="marketing", entity_id=ordinary, task_type="manual", title="Ordinary task", status="open", source="content_sequence", system_key="content_run:not-a-key", created_at=utc_now_naive(), updated_at=utc_now_naive(), workspace="marketing"))
    await db_session.commit()
    other = (await api.get(f"{BASE}/theme-tasks/{ordinary}", headers=mine)).json()
    assert other["applies"] is False and other["ideas"] == [] and other["run_id"] is None


async def test_it_is_refused_without_the_paid_confirm_and_nothing_is_saved_or_queued(api, db_session):
    _, mine, _, _, run, task_id, ideas = await _waiting(api, db_session)
    for body in ({"backlog_item_id": str(ideas[0].id)}, {"backlog_item_id": str(ideas[0].id), "confirm_paid": False}, {"own_theme": "Mine"}):
        refused = await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json=body)
        assert refused.status_code == 422 and "paid Studio run" in refused.text
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    assert run["theme"] is None
    await db_session.refresh(ideas[0])
    assert ideas[0].status == "accepted"  # the idea was not taken
    assert await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task_id)) == "open"


async def test_with_the_confirm_it_saves_the_idea_as_the_theme_queues_one_draft_and_closes_the_task(api, db_session):
    sid, mine, _, _, run, task_id, ideas = await _waiting(api, db_session)
    done = await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"backlog_item_id": str(ideas[0].id), "confirm_paid": True})
    assert done.status_code == 200, done.text
    assert done.json()["task_open"] is False
    after = await _the_run(api, mine, sid)
    assert after["theme"] == "Idea number 1" and after["agent_state"] == "queued"
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].request["stage"] == "draft"  # queued only; Studio is never called
    await db_session.refresh(ideas[0])
    assert ideas[0].status == "scheduled" and ideas[0].run_id is not None
    assert await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task_id)) == "completed"
    again = await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"own_theme": "x", "confirm_paid": True})
    assert again.status_code == 409 and len((await db_session.scalars(select(StudioRunRecord))).all()) == 1  # no second paid run


async def test_their_own_theme_works_and_a_missing_theme_or_a_switched_off_agent_queues_nothing(api, db_session):
    sid, mine, _, admin, run, task_id, _ = await _waiting(api, db_session)
    assert (await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"confirm_paid": True})).status_code == 422  # no theme chosen
    await _on(api, admin, agent_on=False)
    off = await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"own_theme": "My own angle", "confirm_paid": True})
    assert off.status_code == 409 and "switched off" in off.text
    assert (await db_session.scalars(select(StudioRunRecord))).all() == [] and await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task_id)) == "open"
    await _on(api, admin, agent_on=True)
    assert (await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=mine, json={"own_theme": "My own angle", "confirm_paid": True})).status_code == 200
    assert (await _the_run(api, mine, sid))["theme"] == "My own angle"


async def test_skip_this_period_needs_a_reason_closes_the_task_and_keeps_the_reason(api, db_session):
    sid, mine, _, _, run, task_id, _ = await _waiting(api, db_session)
    assert (await api.post(f"{BASE}/runs/{run['id']}/skip-period", headers=mine, json={})).status_code == 422
    assert (await api.post(f"{BASE}/runs/{run['id']}/skip-period", headers=mine, json={"reason": " "})).status_code == 422
    assert await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task_id)) == "open"
    assert (await api.post(f"{BASE}/runs/{run['id']}/skip-period", headers=mine, json={"reason": "No news this month"})).status_code == 200
    assert await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task_id)) == "dismissed"
    assert "No news this month" in (await _the_run(api, mine, sid))["notes"]
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_other_roles_are_refused(api, db_session):
    from tests.gtm.factories import bearer, make_user, token_for

    _, _, _, _, run, task_id, _ = await _waiting(api, db_session)
    user = await make_user(db_session, role="ae")
    for headers in (bearer(token_for(user, "ae")), {**bearer(token_for(user, "ae")), "X-Workspace": "marketing"}):
        for call in (await api.get(f"{BASE}/theme-tasks/{task_id}", headers=headers), await api.post(f"{BASE}/runs/{run['id']}/theme-and-start", headers=headers, json={"confirm_paid": True}), await api.post(f"{BASE}/runs/{run['id']}/skip-period", headers=headers, json={"reason": "abc"})):
            assert call.status_code == 403
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
