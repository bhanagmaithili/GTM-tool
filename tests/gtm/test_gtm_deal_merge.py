"""Merge two deals at one account (Rakesh, 10 Nov): Head of Sales and admins only, nothing hard-deleted, undoable for 7 days."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.dealcycle.models import DealStateRecord
from gtm.modules.deals import merge
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

NOW = datetime(2026, 11, 10, 18, 0)


def actor(user, role) -> Actor:
    return Actor(user_id=user, email=f"{role}@beacon.li", name=role.title(), role=role)


async def _scene(session):
    ae = await make_user(session, role="ae", name="Ada")
    account = await make_account(session, name="HireVue", domain="hirevue.example", assigned_to_id=ae)
    survivor = await make_deal(session, account, name="HireVue - Beacon", stage="demo_done", assigned_to_id=ae, geography="US")
    other = await make_deal(session, account, name="HireVue (Sam)", stage="demo_scheduled", assigned_to_id=ae, description="Came from the SDR", geography="EMEA")
    return ae, account, survivor, other


async def _count(session, table, deal, column="deal_id") -> int:
    return await session.scalar(text(f"SELECT count(*) FROM {table} WHERE {column} = :d"), {"d": deal})


async def _fill(session, account, survivor, other):
    for deal, n in ((survivor, 2), (other, 3)):
        for _ in range(n):
            await add_activity(session, type="note", source="manual", deal_id=deal, content="n", created_at=NOW - timedelta(days=2))
    await insert_row(session, "meetings", title="Intro", company_id=account, deal_id=other, scheduled_at=NOW - timedelta(days=1), status="completed", manually_linked=False, is_internal=False, meeting_type="discovery", updated_at=NOW)
    await insert_row(session, "deal_stage_history", deal_id=other, from_stage=None, to_stage="demo_scheduled", changed_at=NOW - timedelta(days=3))
    shared, only_theirs = await make_prospect(session, account, first_name="Dana"), await make_prospect(session, account, first_name="Eli")
    for deal, who in ((survivor, shared), (other, shared), (other, only_theirs)):
        await session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role) VALUES (:d, :c, 'champion')"), {"d": deal, "c": who})
    await insert_row(session, "tasks", entity_type="deal", entity_id=other, title="Send pricing", task_type="manual", status="open", priority="medium", created_at=NOW, updated_at=NOW)
    await insert_row(session, "deal_documents", deal_id=survivor, filename="a.pdf", source="upload", sha256="same", created_at=NOW)
    await insert_row(session, "deal_documents", deal_id=other, filename="a-copy.pdf", source="upload", sha256="same", created_at=NOW)  # the same file on both
    await insert_row(session, "deal_documents", deal_id=other, filename="b.pdf", source="upload", sha256="different", created_at=NOW)
    session.add(DealStateRecord(deal_id=other, deal_note={"stands": "x"}))
    await session.commit()
    return shared, only_theirs


async def test_every_table_with_a_deal_id_is_either_moved_or_deliberately_left(db_session):
    found = {row[0] for row in (await db_session.execute(text("SELECT table_name FROM information_schema.columns WHERE column_name = 'deal_id' AND table_schema = 'public'"))).all()}
    assert found - set(merge.MOVED) - set(merge.STAYS) == set(), "a table that hangs on a deal needs a decision: moved on a merge, or left behind with a reason"
    assert not set(merge.MOVED) - found
    for name in merge.MOVED:  # moved by key
        assert await db_session.scalar(text("SELECT count(*) FROM information_schema.columns WHERE table_name = :t AND column_name = :k"), {"t": name, "k": merge.KEY.get(name, "id")}) == 1, name


async def test_the_preview_says_what_moves_and_changes_nothing(db_session):
    ae, account, survivor, other = await _scene(db_session)
    await _fill(db_session, account, survivor, other)
    shown = await merge.preview(db_session, survivor, other)
    assert shown["moves"]["activities"] == 3 and shown["moves"]["meetings"] == 1 and shown["moves"]["people"] == 1 and shown["moves"]["tasks"] == 1 and shown["fills"] == ["description"]
    assert await _count(db_session, "activities", other) == 3 and await _count(db_session, "meetings", other) == 1


async def test_a_merge_moves_what_hangs_on_the_other_deal_and_leaves_it_soft_deleted_with_a_journal(db_session):
    ae, account, survivor, other = await _scene(db_session)
    shared, only_theirs = await _fill(db_session, account, survivor, other)
    head = await make_user(db_session, role="sales_head", name="John")
    record = await merge.merge(db_session, actor(head, "sales_head"), survivor, other, NOW)
    await db_session.commit()
    assert await _count(db_session, "activities", survivor) == 2 + 3 + 1 and await _count(db_session, "activities", other) == 0  # their 3, and the note saying it was merged
    assert await _count(db_session, "meetings", survivor) == 1 and await _count(db_session, "deal_stage_history", survivor) == 1
    assert await _count(db_session, "tasks", survivor, "entity_id") == 1
    assert await _count(db_session, "deal_contacts", survivor) == 2 and await _count(db_session, "deal_contacts", other) == 1  # Eli moved; Dana, already there, stays on the old one
    assert await _count(db_session, "deal_documents", survivor) == 2 and await _count(db_session, "deal_documents", other) == 1  # b.pdf moved; the same file stays behind
    assert await _count(db_session, "deal_cycle_state", other) == 1  # its own deal-cycle state stays
    row = (await db_session.execute(text("SELECT deleted_at, stakeholder_count FROM deals WHERE id = :d"), {"d": other})).one()
    assert row.deleted_at == NOW and row.stakeholder_count == 1  # soft-deleted, never hard-deleted
    kept = (await db_session.execute(text("SELECT description, geography, stakeholder_count FROM deals WHERE id = :d"), {"d": survivor})).one()
    assert kept.description == "Came from the SDR" and kept.geography == "US" and kept.stakeholder_count == 2  # an empty value filled, its own kept
    assert record.undo_until == NOW + timedelta(days=7) and record.summary["moved"]["activities"] == 3 and record.journal["filled"] == {"description": None}


async def test_an_expansion_play_follows_the_surviving_deal_and_goes_back_on_undo(db_session):
    from gtm.modules.expansion.models import ExpansionMilestoneRecord as Milestone
    from gtm.modules.expansion.models import ExpansionPlayRecord as Play

    ae, account, survivor, other = await _scene(db_session)
    milestone = Milestone(id=uuid.uuid4(), account_id=account, kind="go_live", title="Went live", source="manual")
    db_session.add(milestone)
    await db_session.flush()
    play = Play(id=uuid.uuid4(), account_id=account, milestone_id=milestone.id, title="Expansion play", status="accepted", deal_id=other)
    db_session.add(play)
    await db_session.commit()
    head = await make_user(db_session, role="sales_head", name="John")
    record = await merge.merge(db_session, actor(head, "sales_head"), survivor, other, NOW)
    await db_session.commit()
    assert await _count(db_session, "expansion_plays", survivor) == 1 and await _count(db_session, "expansion_plays", other) == 0  # the play follows the deal that stays
    assert record.summary["moved"]["expansion_plays"] == 1
    await merge.undo(db_session, actor(head, "sales_head"), record.id, NOW + timedelta(days=1))
    await db_session.commit()
    assert await _count(db_session, "expansion_plays", other) == 1 and await _count(db_session, "expansion_plays", survivor) == 0


async def test_a_merge_can_be_undone_for_seven_days_and_puts_back_exactly_what_moved(db_session):
    ae, account, survivor, other = await _scene(db_session)
    await _fill(db_session, account, survivor, other)
    head = await make_user(db_session, role="sales_head", name="John")
    record = await merge.merge(db_session, actor(head, "sales_head"), survivor, other, NOW)
    await db_session.commit()
    with pytest.raises(Conflict):
        await merge.undo(db_session, actor(head, "sales_head"), record.id, NOW + timedelta(days=7, minutes=1))
    await merge.undo(db_session, actor(head, "sales_head"), record.id, NOW + timedelta(days=6))
    await db_session.commit()
    assert await _count(db_session, "activities", other) == 3 and await _count(db_session, "meetings", other) == 1 and await _count(db_session, "tasks", other, "entity_id") == 1
    assert await _count(db_session, "deal_contacts", other) == 2 and await _count(db_session, "deal_contacts", survivor) == 1 and await _count(db_session, "deal_documents", other) == 2
    row = (await db_session.execute(text("SELECT deleted_at, description, stakeholder_count FROM deals WHERE id = :d"), {"d": other})).one()
    assert row.deleted_at is None and row.stakeholder_count == 2
    assert (await db_session.scalar(text("SELECT description FROM deals WHERE id = :d"), {"d": survivor})) is None  # the filled value goes back to empty
    with pytest.raises(Conflict):
        await merge.undo(db_session, actor(head, "sales_head"), record.id, NOW + timedelta(days=6))  # not twice


async def test_only_the_head_of_sales_and_admins_can_merge_or_undo(db_session):
    ae, account, survivor, other = await _scene(db_session)
    sdr = await make_user(db_session, role="sdr", name="Sam")
    for role, user in (("ae", ae), ("sdr", sdr)):
        with pytest.raises(Forbidden):
            await merge.merge(db_session, actor(user, role), survivor, other, NOW)
    admin = await make_user(db_session, role="admin", name="Root")
    record = await merge.merge(db_session, actor(admin, "admin"), survivor, other, NOW)
    with pytest.raises(Forbidden):
        await merge.undo(db_session, actor(ae, "ae"), record.id, NOW)


async def test_only_two_live_deals_at_one_account_can_be_merged(db_session):
    ae, account, survivor, other = await _scene(db_session)
    elsewhere = await make_deal(db_session, await make_account(db_session, name="Other", domain="other.example", assigned_to_id=ae), name="Other - Beacon", stage="demo_done", assigned_to_id=ae)
    head = await make_user(db_session, role="sales_head", name="John")
    with pytest.raises(Unprocessable):
        await merge.merge(db_session, actor(head, "sales_head"), survivor, elsewhere, NOW)  # another account: merge the accounts first
    with pytest.raises(Unprocessable):
        await merge.merge(db_session, actor(head, "sales_head"), survivor, survivor, NOW)
    await merge.merge(db_session, actor(head, "sales_head"), survivor, other, NOW)
    with pytest.raises(Exception):  # noqa: B017, PT011 - the merged-away deal is gone from every current view
        await merge.merge(db_session, actor(head, "sales_head"), survivor, other, NOW)


async def test_the_endpoints_follow_the_same_rules(db_session, api):
    ae, account, survivor, other = await _scene(db_session)
    await _fill(db_session, account, survivor, other)
    head = await make_user(db_session, role="sales_head", name="John")
    await db_session.commit()
    assert (await api.get(f"/api/v2/deals/{survivor}/merge-preview", params={"other_id": str(other)}, headers=bearer(token_for(ae, "ae")))).status_code == 403
    assert (await api.post(f"/api/v2/deals/{survivor}/merge", json={"other_id": str(other)}, headers=bearer(token_for(ae, "ae")))).status_code == 403
    headers = bearer(token_for(head, "sales_head"))
    shown = await api.get(f"/api/v2/deals/{survivor}/merge-preview", params={"other_id": str(other)}, headers=headers)
    assert shown.status_code == 200 and shown.json()["moves"]["activities"] == 3
    made = await api.post(f"/api/v2/deals/{survivor}/merge", json={"other_id": str(other)}, headers=headers)
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["can_undo"] is True and body["survivor_name"] == "HireVue - Beacon" and body["moved"]["activities"] == 3
    listed = await api.get(f"/api/v2/deals/{survivor}/merges", headers=headers)
    assert [m["id"] for m in listed.json()] == [body["id"]]
    undone = await api.post(f"/api/v2/deals/merges/{body['id']}/undo", headers=headers)
    assert undone.status_code == 200 and undone.json()["undone_at"] and undone.json()["can_undo"] is False
