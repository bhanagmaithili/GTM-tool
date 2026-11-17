"""Backlog redesign P1: the channel list's new fields, the order of Up next (Move up), Back to review, and that the runner takes the new top idea."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from gtm.modules.marketing_backlog import fill_waiting
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_client_facts import MARKETING
from tests.gtm.test_gtm_marketing_backlog import URL, agent_item, make_channel, marketer
from tests.gtm.test_gtm_marketing_backlog_fill_waiting import _runs, _waiting_run

T0 = datetime(2026, 1, 1, 9, 0, 0)  # only the order matters, never the clock


async def _queue(db_session, channel, titles, *, same_time=False):
    out = []
    for n, title in enumerate(titles):
        out.append(await agent_item(db_session, channel, title=title, status="accepted", accepted_at=T0 if same_time else T0 + timedelta(minutes=n)))
    await db_session.commit()
    return out


async def _titles(api, headers, channel):
    rows = (await api.get(f"{URL}/items", headers=headers, params={"channel_id": str(channel.id), "status": "accepted"})).json()
    return [r["title"] for r in rows]


async def test_the_channel_list_carries_the_new_fields(api, db_session):
    owner, mine = await marketer(db_session)
    _, other = await marketer(db_session)
    _, head = await marketer(db_session, role="marketing_head")
    channel = await make_channel(db_session, owner=owner)
    parked = await make_channel(db_session, owner=owner, name="Old channel")
    channel.target_count, channel.target_per, parked.state = 1, "week", "parked"
    await agent_item(db_session, channel, title="Waiting idea")
    first, _ = await _queue(db_session, channel, ["First up", "Second up"])
    await db_session.commit()
    rows = {c["name"]: c for c in (await api.get(f"{URL}/channels", headers=mine)).json()}
    got = rows[channel.name]
    assert (got["to_review"], got["up_next"], got["is_mine"], got["can_manage"], got["parked"], got["cadence"], got["running"], got["next_run"]) == (1, 2, True, True, False, "1 per week", False, None)
    assert rows["Old channel"]["parked"] is True
    seen_by_head = {c["name"]: c for c in (await api.get(f"{URL}/channels", headers=head)).json()}[channel.name]
    assert (seen_by_head["is_mine"], seen_by_head["can_manage"]) == (False, True)  # a head can act but the channel is not "mine"
    seen_by_other = {c["name"]: c for c in (await api.get(f"{URL}/channels", headers=other)).json()}[channel.name]
    assert (seen_by_other["is_mine"], seen_by_other["can_manage"]) == (False, False)  # read-only for a non-owner
    assert first.id


async def test_move_up_swaps_with_the_idea_above_and_the_top_one_cannot_go_higher(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    a, b, c = await _queue(db_session, channel, ["Idea A", "Idea B", "Idea C"])
    assert (await api.post(f"{URL}/items/{c.id}/move-up", headers=mine)).status_code == 200
    assert await _titles(api, mine, channel) == ["Idea A", "Idea C", "Idea B"]
    assert (await api.post(f"{URL}/items/{c.id}/move-up", headers=mine)).status_code == 200
    assert await _titles(api, mine, channel) == ["Idea C", "Idea A", "Idea B"]
    top = await api.post(f"{URL}/items/{c.id}/move-up", headers=mine)
    assert top.status_code == 409 and "already on top" in top.text
    assert a.id and b.id


async def test_move_up_breaks_a_tie_in_accepted_at(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    items = await _queue(db_session, channel, ["Tie one", "Tie two"], same_time=True)
    last = max(items, key=lambda i: str(i.id))  # equal times are ordered by id: the later id is second
    first_title = min(items, key=lambda i: str(i.id)).title
    assert await _titles(api, mine, channel) == [first_title, last.title]
    assert (await api.post(f"{URL}/items/{last.id}/move-up", headers=mine)).status_code == 200
    assert await _titles(api, mine, channel) == [last.title, first_title]


async def test_only_up_next_ideas_move_and_scheduled_or_waiting_ones_are_not_in_the_queue(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    a, b = await _queue(db_session, channel, ["In queue A", "In queue B"])
    scheduled = await agent_item(db_session, channel, title="Already taken", status="scheduled", accepted_at=T0 - timedelta(days=1))
    waiting = await agent_item(db_session, channel, title="Waits for approval", status="accepted", accepted_at=T0 - timedelta(days=2), awaiting_approval=True)
    suggested = await agent_item(db_session, channel, title="Not accepted")
    await db_session.commit()
    for idea in (scheduled, waiting, suggested):
        assert (await api.post(f"{URL}/items/{idea.id}/move-up", headers=mine)).status_code == 409
    assert (await api.post(f"{URL}/items/{b.id}/move-up", headers=mine)).status_code == 200  # the scheduled and waiting ones do not count as "above"
    assert await _titles(api, mine, channel) == ["Waits for approval", "In queue B", "In queue A"]
    assert a.id


async def test_back_to_review_returns_an_accepted_idea_and_refuses_a_scheduled_one(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    (a,) = await _queue(db_session, channel, ["Take it back"])
    scheduled = await agent_item(db_session, channel, title="Taken by a run", status="scheduled", accepted_at=T0)
    await db_session.commit()
    back = await api.post(f"{URL}/items/{a.id}/back-to-review", headers=mine)
    assert back.status_code == 200 and (back.json()["status"], back.json()["accepted_at"], back.json()["accepted_by"]) == ("suggested", None, None)
    assert (await api.post(f"{URL}/items/{a.id}/back-to-review", headers=mine)).status_code == 409  # now it is Suggested, not Up next
    assert (await api.post(f"{URL}/items/{scheduled.id}/back-to-review", headers=mine)).status_code == 409
    assert (await api.post(f"{URL}/items/{a.id}/accept", headers=mine)).status_code == 200  # and it can be accepted again


async def test_a_non_owner_is_read_only_a_head_and_an_admin_can_move_and_other_roles_get_403(api, db_session):
    owner, mine = await marketer(db_session)
    _, other = await marketer(db_session)
    _, head = await marketer(db_session, role="marketing_head")
    channel = await make_channel(db_session, owner=owner)
    a, b, c = await _queue(db_session, channel, ["One", "Two", "Three"])
    assert (await api.post(f"{URL}/items/{b.id}/move-up", headers=other)).status_code == 403
    assert (await api.post(f"{URL}/items/{b.id}/back-to-review", headers=other)).status_code == 403
    assert await _titles(api, mine, channel) == ["One", "Two", "Three"]
    assert (await api.post(f"{URL}/items/{b.id}/move-up", headers=head)).status_code == 200
    admin = await make_user(db_session, role="admin")
    assert (await api.post(f"{URL}/items/{c.id}/move-up", headers={**bearer(token_for(admin, "admin")), **MARKETING})).status_code == 200
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), "X-Workspace": "partner"}):
            for path in (f"/items/{a.id}/move-up", f"/items/{a.id}/back-to-review"):
                assert (await api.post(URL + path, headers=headers)).status_code == 403, (role, path)
            assert (await api.get(f"{URL}/channels", headers=headers)).status_code == 403, role


async def test_the_runner_takes_the_idea_that_was_moved_to_the_top(api, db_session):
    _, owner, mine, channel = await _waiting_run(api, db_session, switch=True)
    a, b = await _queue(db_session, channel, ["Was first", "Was second"])
    assert (await api.post(f"{URL}/items/{b.id}/move-up", headers=mine)).status_code == 200
    assert await fill_waiting.fill(db_session, utc_now_naive()) == 1
    await db_session.commit()
    assert (await _runs(db_session))[0].theme == "Was second"
    rows = {i.title: i.status for i in (await db_session.scalars(select(Item).where(Item.channel_id == channel.id))).all()}
    assert rows == {"Was first": "accepted", "Was second": "scheduled"}
    assert a.id and owner


async def test_reopen_takes_an_accepted_unscheduled_idea_back_to_suggested(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    (a,) = await _queue(db_session, channel, ["Reopen me"])
    scheduled = await agent_item(db_session, channel, title="Taken already", status="scheduled", accepted_at=T0)
    await db_session.commit()
    back = await api.post(f"{URL}/items/{a.id}/reopen", headers=mine)
    assert back.status_code == 200 and back.json()["status"] == "suggested" and back.json()["accepted_at"] is None
    assert (await api.post(f"{URL}/items/{scheduled.id}/reopen", headers=mine)).status_code == 409  # a scheduled idea stays with its run
