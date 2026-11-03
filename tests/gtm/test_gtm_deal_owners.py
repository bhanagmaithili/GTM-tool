"""A deal's owner is its account's AE by default (spec 45).

An empty slot, or one pointing at someone who's left, takes the account's AE or SDR when the deal is created, moves to a
live stage, or its account's AE changes. One someone set stays. A live deal nobody can own is listed in Day review with
Set owner, and the clean-up shows what it would do before it does it.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import text

from gtm.modules.dealcycle import dayreview, store
from gtm.modules.deals import owners
from gtm.modules.deals.models import DealRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_deal, make_user

NOW = utc_now_naive()


async def _person(session, role="ae", name="Ada", *, is_active=True) -> Actor:
    address = f"{name.lower()}{uuid.uuid4().hex[:6]}@beacon.li"
    user = await make_user(session, role=role, name=name, email=address, is_active=is_active)
    return Actor(user_id=user, email=address, name=name, role=role)


async def _slots(session, deal_id) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    row = (await session.execute(text("SELECT assigned_to_id, sdr_id FROM deals WHERE id = :id"), {"id": deal_id})).one()
    return row.assigned_to_id, row.sdr_id


async def _history(session, deal_id) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE deal_id = :id AND type = 'field_change' ORDER BY created_at"), {"id": deal_id})).scalars())


async def _legacy_user(session, user_id):
    from app.models.user import User

    return await session.get(User, user_id)


async def test_a_new_ae_on_an_account_fills_its_empty_deals_and_keeps_the_ones_someone_set(db_session):
    from app.api.v1.endpoints.assignments import AssignRequest, assign_company

    admin = await _person(db_session, "admin", "Annie")
    pravalika, bhavya, sdr = await _person(db_session, "ae", "Pravalika"), await _person(db_session, "ae", "Bhavya"), await _person(db_session, "sdr", "Will")
    left = await _person(db_session, "ae", "Former", is_active=False)
    account = await make_account(db_session, name="PowerPlan", sdr_id=sdr.user_id)
    empty = await make_deal(db_session, account, name="PowerPlan", stage="demo_done", sdr_id=uuid.uuid4())  # an SDR the CRM no longer has
    chosen = await make_deal(db_session, account, name="PowerPlan 2025", stage="cold", assigned_to_id=bhavya.user_id)
    leaver = await make_deal(db_session, account, name="PowerPlan old", stage="backlog", assigned_to_id=left.user_id)
    await db_session.commit()

    await assign_company(company_id=account, body=AssignRequest(user_id=pravalika.user_id, role="ae"), session=db_session, actor=await _legacy_user(db_session, admin.user_id), background_tasks=BackgroundTasks(), origin=None)

    assert await _slots(db_session, empty) == (pravalika.user_id, sdr.user_id)
    assert await _history(db_session, empty) == [f"{owners.OWNER_SET}; {owners.SDR_SET}"]
    assert await _slots(db_session, chosen) == (bhavya.user_id, None)  # On an older deal someone's pick stays (a live one follows the account: spec 45.5). An empty SDR is sourcing credit, so it isn't filled later.
    assert (await _slots(db_session, leaver))[0] == pravalika.user_id  # Someone who's left counts as nobody.


async def test_a_deal_takes_the_account_ae_when_its_created_and_when_it_moves_to_a_live_stage(db_session):
    from app.api.v1.endpoints.deals import create_deal, move_stage, DealStageMoveRequest
    from app.models.deal import DealCreate

    rep, sdr = await _person(db_session, "ae", "Sandeep"), await _person(db_session, "sdr", "Dyuthith")
    account = await make_account(db_session, name="Kinaxis", assigned_to_id=rep.user_id, sdr_id=sdr.user_id)
    await db_session.commit()
    made = await create_deal(DealCreate(name="Kinaxis", company_id=account, stage="demo_scheduled"), db_session, await _legacy_user(db_session, rep.user_id))
    assert (made.assigned_to_id, made.sdr_id) == (rep.user_id, sdr.user_id) and await _history(db_session, made.id) == [f"{owners.OWNER_SET}; {owners.SDR_SET}"]

    # A parked deal from before keeps its empty owner until someone's working it again.
    parked = await make_deal(db_session, account, name="Kinaxis 2025", stage="cold")
    await db_session.commit()
    assert await _slots(db_session, parked) == (None, None)
    moved = await move_stage(parked, DealStageMoveRequest(stage="demo_scheduled"), db_session, await _legacy_user(db_session, rep.user_id), BackgroundTasks())
    assert moved.assigned_to_id == rep.user_id and owners.OWNER_SET in await _history(db_session, parked)
    assert moved.sdr_id is None  # The SDR is sourcing credit: only a new deal takes the account's.


async def test_a_live_deal_nobody_owns_is_in_day_review_with_set_owner_for_john_and_admins(db_session):
    john, ae = await _person(db_session, "sales_head", "John"), await _person(db_session, "ae", "Pravalika")
    (await store.settings_of(db_session)).john_email = john.email.lower()
    left = await _person(db_session, "ae", "Former", is_active=False)
    no_ae = await make_account(db_session, name="Luminance")
    nobody = await make_deal(db_session, no_ae, name="Luminance", stage="new_stage_18")
    gone = await make_deal(db_session, no_ae, name="Luminance old", stage="demo_done", assigned_to_id=left.user_id)
    parked = await make_deal(db_session, no_ae, name="Luminance 2025", stage="cold")
    await db_session.commit()

    review = await dayreview.build(db_session, NOW)
    listed = {row.deal_id: row for row in review.no_owner}
    assert set(listed) >= {nobody, gone} and parked not in listed and listed[nobody].text == owners.NO_OWNER
    assert listed[gone].owner is None  # Not "Former teammate": asking them would reach nobody.
    choices = [row.id for row in review.owner_choices]
    assert {john.user_id, ae.user_id} <= set(choices) and left.user_id not in choices
    assert "Live deals with no owner:" in dayreview.digest(review)[1]

    with pytest.raises(Unprocessable):
        await dayreview.ask_for_update(db_session, john, nobody, NOW)
    with pytest.raises(Forbidden):
        await dayreview.set_owner(db_session, ae, nobody, ae.user_id, NOW)
    with pytest.raises(Unprocessable):
        await dayreview.set_owner(db_session, john, nobody, left.user_id, NOW)
    await dayreview.set_owner(db_session, john, nobody, ae.user_id, NOW)
    assert (await _slots(db_session, nobody))[0] == ae.user_id and await _history(db_session, nobody) == ["Owner set to Pravalika"]
    with pytest.raises(Conflict):
        await dayreview.set_owner(db_session, john, nobody, john.user_id, NOW)
    await dayreview.ask_for_update(db_session, john, nobody, NOW)


async def test_the_set_owner_route_is_for_the_day_review_people(db_session, api):
    from tests.gtm.factories import bearer, token_for

    admin, ae = await _person(db_session, "admin", "Annie"), await _person(db_session, "ae", "Bhavya")
    deal = await make_deal(db_session, await make_account(db_session, name="Invoca"), name="Invoca", stage="new_stage_18")
    await db_session.commit()
    path = f"/api/v2/deal-cycle/deals/{deal}/owner"
    assert (await api.post(path, headers=bearer(token_for(ae.user_id)), json={"user_id": str(ae.user_id)})).status_code == 403
    assert (await api.post(path, headers=bearer(token_for(admin.user_id, "admin")), json={"user_id": str(ae.user_id)})).status_code == 204
    assert (await db_session.get(DealRecord, deal, populate_existing=True)).assigned_to_id == ae.user_id


async def test_the_clean_up_shows_what_it_would_do_and_only_changes_it_when_applied(db_session):
    from gtm.tools import deal_owner_cleanup

    sandeep, will = await _person(db_session, "ae", "Sandeep"), await _person(db_session, "sdr", "Will")
    with_ae = await make_account(db_session, name="Neeyamo", assigned_to_id=sandeep.user_id, sdr_id=will.user_id)
    no_ae = await make_account(db_session, name="Kantata")
    fill = await make_deal(db_session, with_ae, name="Neeyamo", stage="reprospect", sdr_id=uuid.uuid4())
    kept = await make_deal(db_session, with_ae, name="Neeyamo upsell", stage="demo_done", assigned_to_id=will.user_id)
    left = await make_deal(db_session, no_ae, name="Kantata - Kurt Kilgore", stage="demo_done")
    won = await make_deal(db_session, with_ae, name="Neeyamo 2025", stage="closed_won")
    await db_session.commit()

    lines = await deal_owner_cleanup.run(db_session, apply=False)
    said = "\n".join(lines)
    assert "Neeyamo | reprospect | Neeyamo | owner: empty -> Sandeep" in said and "SDR: a removed user" in said
    assert "Kantata - Kurt Kilgore | demo_done | Kantata | owner: empty" in said and "Neeyamo upsell | demo_done | Neeyamo | owner:" not in said
    await db_session.rollback()
    assert (await _slots(db_session, fill))[0] is None and await _history(db_session, fill) == []

    await deal_owner_cleanup.run(db_session, apply=True)
    await db_session.commit()
    assert await _slots(db_session, fill) == (sandeep.user_id, will.user_id)
    assert await _slots(db_session, kept) == (will.user_id, None)  # Its owner stays, and so does its empty SDR.
    assert await _slots(db_session, left) == (None, None)
    assert await _slots(db_session, won) == (None, None)  # Won is history: whose it was doesn't change.
