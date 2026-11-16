"""Marketing backlog (X-8 P1): ideas per channel, decided on by the channel's owner; duplicates, rejection reasons, counters; Marketing only."""
from __future__ import annotations

import uuid

from sqlalchemy import text

from gtm.modules.marketing_backlog import service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_client_facts import MARKETING

URL = "/api/v2/marketing-backlog"


async def marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def make_channel(session, *, owner=None, name="Pillar pages (5)", motion_key=None):
    motion = MotionRecord(id=uuid.uuid4(), key=motion_key or f"m-{uuid.uuid4().hex[:6]}", name="Be found")
    session.add(motion)
    await session.flush()
    channel = ChannelRecord(id=uuid.uuid4(), motion_id=motion.id, name=name, owner_user_id=owner)
    session.add(channel)
    await session.flush()
    return channel


async def agent_item(session, channel, title="Implementation automation vs. services", **over):
    now = utc_now_naive()
    item = Item(id=uuid.uuid4(), channel_id=channel.id, title=title, dedupe_key=service.normalise(title), source="agent", created_at=now, updated_at=now, **{"status": "suggested", **over})
    session.add(item)
    await session.flush()
    return item


async def test_the_owner_adds_accepts_and_rejects_and_a_duplicate_is_refused(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    added = await api.post(URL + "/items", headers=mine, json={"channel_id": str(channel.id), "title": "Pillar page: What is implementation automation?", "why_now": "Searches are rising"})
    assert added.status_code == 201, added.text
    body = added.json()
    assert (body["status"], body["source"], body["source_label"].startswith("Added by"), body["can_manage"]) == ("accepted", "person", True, True)  # the owner's own decision
    dup = await api.post(URL + "/items", headers=mine, json={"channel_id": str(channel.id), "title": "pillar page - what is implementation automation"})
    assert dup.status_code == 409 and "already in the backlog" in dup.text  # one idea, however it is punctuated

    suggested = await agent_item(db_session, channel)
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{suggested.id}/reject", headers=mine, json={"reason": "x"})).status_code == 422  # a reason is required
    accepted = await api.post(f"{URL}/items/{suggested.id}/accept", headers=mine)
    assert accepted.status_code == 200 and accepted.json()["status"] == "accepted" and accepted.json()["accepted_by"]["id"] == str(owner)
    assert (await api.post(f"{URL}/items/{suggested.id}/accept", headers=mine)).status_code == 409  # only a Suggested idea can be accepted
    rejected = await api.post(f"{URL}/items/{suggested.id}/reject", headers=mine, json={"reason": "We already cover this in the guide"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected" and rejected.json()["reject_reason"].startswith("We already")
    again = await api.post(URL + "/items", headers=mine, json={"channel_id": str(channel.id), "title": "Implementation automation vs services"})
    assert again.status_code == 409 and "rejected" in again.text  # a rejected idea is kept so it is not suggested again
    reopened = await api.post(f"{URL}/items/{suggested.id}/reopen", headers=mine)
    assert reopened.status_code == 200 and reopened.json()["status"] == "suggested"
    assert [e["kind"] for e in (await api.get(f"{URL}/items/{suggested.id}", headers=mine)).json()["events"]] == ["accepted", "rejected", "reopened"]


async def test_only_the_channel_owner_a_marketing_head_or_an_admin_decides_but_every_marketer_reads(api, db_session):
    owner, mine = await marketer(db_session)
    other, theirs = await marketer(db_session)
    head, heads = await marketer(db_session, role="marketing_head")
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel)
    await db_session.commit()
    assert (await api.get(f"{URL}/items?channel_id={channel.id}", headers=theirs)).status_code == 200
    channels = (await api.get(f"{URL}/channels", headers=theirs)).json()
    assert [(c["name"], c["can_manage"], c["owner"]["id"]) for c in channels if c["id"] == str(channel.id)] == [("Pillar pages (5)", False, str(owner))]
    for call in (api.post(f"{URL}/items/{item.id}/accept", headers=theirs), api.post(URL + "/items", headers=theirs, json={"channel_id": str(channel.id), "title": "Not mine to add"})):
        assert (await call).status_code == 403
    assert (await api.post(f"{URL}/items/{item.id}/accept", headers=heads)).status_code == 200  # a Marketing head decides anywhere
    second = await agent_item(db_session, channel, title="A second idea")
    await db_session.commit()
    assert (await api.post(f"{URL}/items/{second.id}/accept", headers=admin_headers)).status_code == 200


async def test_an_edit_keeps_the_duplicate_guard_and_only_suggested_or_accepted_ideas_can_change(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    first, second = await agent_item(db_session, channel, title="First idea"), await agent_item(db_session, channel, title="Second idea")
    second.status = "scheduled"
    await db_session.commit()
    ok = await api.patch(f"{URL}/items/{first.id}", headers=mine, json={"audience": "VP of Professional Services", "title": "First idea, reworded"})
    assert ok.status_code == 200 and ok.json()["audience"] == "VP of Professional Services" and ok.json()["title"] == "First idea, reworded"
    assert (await api.patch(f"{URL}/items/{first.id}", headers=mine, json={"title": "second idea"})).status_code == 409  # that title is taken
    assert (await api.patch(f"{URL}/items/{second.id}", headers=mine, json={"angle": "x"})).status_code == 409  # a Scheduled idea is with a run: no edits


async def test_counters_and_the_ready_count_that_x9_reads(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    ids = [(await agent_item(db_session, channel, title=f"Idea {n}")).id for n in range(4)]
    await db_session.commit()
    await api.post(f"{URL}/items/{ids[0]}/accept", headers=mine)
    await api.post(f"{URL}/items/{ids[1]}/accept", headers=mine)
    await api.post(f"{URL}/items/{ids[2]}/reject", headers=mine, json={"reason": "Off brand"})
    counters = next(c for c in (await api.get(f"{URL}/channels", headers=mine)).json() if c["id"] == str(channel.id))["counters"]
    assert (counters["suggested"], counters["accepted"], counters["rejected"], counters["ever_accepted"], counters["ever_rejected"], counters["accept_rate"]) == (1, 2, 1, 2, 1, 0.667)
    assert await service.count_ready(db_session, channel.id) == 2 and not await service.running_low(db_session, channel.id) and await service.running_low(db_session, channel.id, low=3)
    accepted = (await api.get(f"{URL}/items?channel_id={channel.id}&status=accepted", headers=mine)).json()
    assert [i["title"] for i in accepted] == ["Idea 0", "Idea 1"]  # the next to be taken is on top


async def test_the_backlog_is_for_marketing_only(api, db_session):
    owner, mine = await marketer(db_session)
    channel = await make_channel(db_session, owner=owner)
    item = await agent_item(db_session, channel)
    await db_session.commit()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(f"{URL}/channels", headers=headers), await api.get(f"{URL}/items", headers=headers), await api.get(f"{URL}/items/{item.id}", headers=headers),
                await api.post(f"{URL}/items", headers=headers, json={"channel_id": str(channel.id), "title": "Sneaky idea"}), await api.patch(f"{URL}/items/{item.id}", headers=headers, json={"angle": "x"}),
                await api.post(f"{URL}/items/{item.id}/accept", headers=headers), await api.post(f"{URL}/items/{item.id}/reject", headers=headers, json={"reason": "nope"}),
                await api.post(f"{URL}/items/{item.id}/reopen", headers=headers),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 8, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
