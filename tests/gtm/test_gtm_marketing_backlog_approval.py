"""Marketing backlog (X-8 P5): the optional approval step for the agent's suggestions (OFF by default). The owner accepting an agent suggestion sends it to the approver; ideas people add never take it; nobody behind the role shows on Needs a person."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_backlog import MARKETING, URL, agent_item, make_channel, marketer


async def _admin(session):
    admin = await make_user(session, role="admin")
    return admin, {**bearer(token_for(admin, "admin")), **MARKETING}


async def _step_tasks(session, item_id):
    return (await session.execute(select(tasks.c.title, tasks.c.status, tasks.c.assigned_to_id, tasks.c.action_payload, tasks.c.program).where(tasks.c.system_key == f"backlog_accept:{item_id}"))).all()


async def test_with_the_step_off_the_owner_alone_accepts_as_before_and_only_an_admin_can_change_it(api, db_session):
    owner, mine = await marketer(db_session)
    approver, _ = await marketer(db_session)
    _, admin_headers = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel)
    await db_session.commit()
    assert (await api.get(f"{URL}/accept-step", headers=mine)).json() == {"on": False, "approver": None, "role": None, "role_label": None}
    accepted = await api.post(f"{URL}/items/{item.id}/accept", headers=mine)
    assert accepted.json()["status"] == "accepted" and accepted.json()["awaiting_approval"] is False  # off: unchanged

    assert (await api.put(f"{URL}/accept-step", headers=mine, json={"on": True, "approver_id": str(approver)})).status_code == 403  # only an admin
    assert (await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True})).status_code == 422  # name who approves
    assert (await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "approver_id": str(approver), "role": "product"})).status_code == 422  # a person or a role, not both
    assert (await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "role": "demo_team"})).status_code == 422  # a role with nobody behind it
    saved = await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "approver_id": str(approver)})
    assert saved.status_code == 200 and saved.json()["on"] is True and saved.json()["approver"]["id"] == str(approver)


async def test_an_agent_suggestion_waits_for_the_approver_who_approves_or_declines_it_and_a_persons_own_idea_does_not(api, db_session):
    owner, mine = await marketer(db_session)
    approver, theirs = await marketer(db_session)
    _, other = await marketer(db_session)
    _, admin_headers = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    first, second = await agent_item(db_session, channel, title="First suggestion"), await agent_item(db_session, channel, title="Second suggestion")
    await db_session.commit()
    await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "approver_id": str(approver)})

    waiting = await api.post(f"{URL}/items/{first.id}/accept", headers=mine)
    assert waiting.status_code == 200 and (waiting.json()["status"], waiting.json()["awaiting_approval"]) == ("suggested", True)
    assert (await api.post(f"{URL}/items/{first.id}/accept", headers=mine)).status_code == 409  # already waiting
    assert [(t.status, t.assigned_to_id) for t in await _step_tasks(db_session, first.id)] == [("open", approver)]  # the approver gets the task
    seen_by_owner, seen_by_approver = (await api.get(f"{URL}/items/{first.id}", headers=mine)).json(), (await api.get(f"{URL}/items/{first.id}", headers=theirs)).json()
    assert (seen_by_owner["can_approve"], seen_by_approver["can_approve"]) == (False, True)
    assert (await api.post(f"{URL}/items/{first.id}/approve", headers=other)).status_code == 403  # not their step
    assert (await api.post(f"{URL}/items/{first.id}/approve", headers=mine)).status_code == 403  # the owner who accepted does not approve their own
    approved = await api.post(f"{URL}/items/{first.id}/approve", headers=theirs)
    assert approved.status_code == 200 and (approved.json()["status"], approved.json()["awaiting_approval"], approved.json()["accepted_by"]["id"]) == ("accepted", False, str(approver))
    assert (await api.post(f"{URL}/items/{first.id}/approve", headers=theirs)).status_code == 409  # no longer waiting
    assert [t.status for t in await _step_tasks(db_session, first.id)] == ["dismissed"]
    assert [e["kind"] for e in approved.json()["events"]] == ["approval_requested", "approved"]

    await api.post(f"{URL}/items/{second.id}/accept", headers=mine)
    assert (await api.post(f"{URL}/items/{second.id}/decline", headers=theirs, json={"reason": "x"})).status_code == 422  # a reason is required
    declined = await api.post(f"{URL}/items/{second.id}/decline", headers=theirs, json={"reason": "Off our positioning"})
    assert (declined.json()["status"], declined.json()["reject_reason"]) == ("rejected", "Off our positioning")

    mine_added = await api.post(URL + "/items", headers=mine, json={"channel_id": str(channel.id), "title": "My own idea"})
    assert (mine_added.json()["status"], mine_added.json()["awaiting_approval"]) == ("accepted", False)  # the owner's own decision never takes the step


async def test_a_role_with_nobody_behind_it_puts_the_approval_on_the_needs_a_person_queue_and_an_admin_can_still_approve(api, db_session):
    owner, mine = await marketer(db_session)
    _, admin_headers = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel)
    await db_session.commit()
    assert (await api.put(f"{URL}/accept-step", headers=admin_headers, json={"on": True, "role": "product"})).json()["role_label"] == "Product"
    await api.post(f"{URL}/items/{item.id}/accept", headers=mine)
    (task,) = await _step_tasks(db_session, item.id)
    assert task.assigned_to_id is None and task.action_payload["owner_role"] == "to_assign" and task.action_payload["channel"] == channel.name  # what the Control panel's Needs a person queue reads
    assert (await api.post(f"{URL}/items/{item.id}/approve", headers=admin_headers)).json()["status"] == "accepted"
    assert [t.status for t in await _step_tasks(db_session, item.id)] == ["dismissed"]
    assert (await db_session.scalar(select(Item.awaiting_approval).where(Item.id == item.id))) is False


async def test_the_approval_step_is_for_marketing_only(api, db_session):
    owner, _ = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel)
    await db_session.commit()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(f"{URL}/accept-step", headers=headers), await api.put(f"{URL}/accept-step", headers=headers, json={"on": False}),
                await api.post(f"{URL}/items/{item.id}/approve", headers=headers), await api.post(f"{URL}/items/{item.id}/decline", headers=headers, json={"reason": "nope"}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 4, (role, [c.status_code for c in calls])
