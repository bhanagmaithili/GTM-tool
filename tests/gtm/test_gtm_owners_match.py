"""A deal and its account always have the same AE and SDR (spec 45.5).

Changing it on a live deal changes the account and its other live deals, unless the person chose "Only this deal". Changing it on the account
changes its live deals. An SDR can't be the AE. Someone who's left shows as Former user, and their accounts are listed as needing an owner.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import text

from gtm.modules.dealcycle import dayreview, store
from gtm.modules.deals import owners, record
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_deal_owners import _history, _legacy_user, _person, _slots

NOW = utc_now_naive()


async def _account_owners(session, account_id) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    row = (await session.execute(text("SELECT assigned_to_id, sdr_id FROM companies WHERE id = :id"), {"id": account_id})).one()
    return row.assigned_to_id, row.sdr_id


async def test_changing_an_accounts_ae_or_sdr_moves_its_live_deals_and_leaves_older_ones(db_session):
    from app.api.v1.endpoints.assignments import AssignRequest, assign_company

    admin = await _person(db_session, "admin", "Annie")
    old, new, picked, will = [await _person(db_session, "ae", name) for name in ("Bhavya", "Pravalika", "Sandeep", "Will")]
    dyuthith = await _person(db_session, "sdr", "Dyuthith")
    account = await make_account(db_session, name="PowerPlan", assigned_to_id=old.user_id)
    live = await make_deal(db_session, account, name="PowerPlan", stage="demo_done", assigned_to_id=picked.user_id)
    parked = await make_deal(db_session, account, name="PowerPlan 2025", stage="cold", assigned_to_id=picked.user_id)
    empty = await make_deal(db_session, account, name="PowerPlan old", stage="backlog")
    won = await make_deal(db_session, account, name="PowerPlan 2024", stage="closed_won", assigned_to_id=will.user_id)
    await db_session.commit()
    actor = await _legacy_user(db_session, admin.user_id)

    await assign_company(company_id=account, body=AssignRequest(user_id=new.user_id, role="ae"), session=db_session, actor=actor, background_tasks=BackgroundTasks(), origin=None)
    assert (await _slots(db_session, live))[0] == new.user_id and owners.OWNER_SET in await _history(db_session, live)
    assert (await _slots(db_session, parked))[0] == picked.user_id  # Not live: someone's pick stays.
    assert (await _slots(db_session, empty))[0] == new.user_id  # Empty: filled, as before.
    assert (await _slots(db_session, won))[0] == will.user_id

    await assign_company(company_id=account, body=AssignRequest(user_id=dyuthith.user_id, role="sdr"), session=db_session, actor=actor, background_tasks=BackgroundTasks(), origin=None)
    assert await _slots(db_session, live) == (new.user_id, dyuthith.user_id)
    assert (await _slots(db_session, parked))[1] is None  # An empty SDR on an older deal is sourcing credit nobody had.


async def test_a_new_ae_on_a_live_deal_moves_the_account_and_its_other_live_deals_unless_only_this_deal(db_session):
    from app.api.v1.endpoints.deals import update_deal
    from app.models.deal import DealUpdate

    admin = await _person(db_session, "admin", "Annie")
    bhavya, pravalika, sandeep = [await _person(db_session, "ae", name) for name in ("Bhavya", "Pravalika", "Sandeep")]
    account = await make_account(db_session, name="Invoca", assigned_to_id=bhavya.user_id)
    first = await make_deal(db_session, account, name="Invoca", stage="demo_done", assigned_to_id=bhavya.user_id)
    second = await make_deal(db_session, account, name="Invoca expansion", stage="demo_scheduled", assigned_to_id=bhavya.user_id)
    await db_session.commit()
    detail = await record.get_deal(db_session, first)
    assert (detail.owner_follows_account, detail.other_live_deals) == (True, 1)
    actor = await _legacy_user(db_session, admin.user_id)

    await update_deal(first, DealUpdate(assigned_to_id=pravalika.user_id), db_session, actor)
    assert (await _account_owners(db_session, account))[0] == pravalika.user_id
    assert (await _slots(db_session, second))[0] == pravalika.user_id

    await update_deal(first, DealUpdate(assigned_to_id=sandeep.user_id, also_account=False), db_session, actor)
    assert (await _slots(db_session, first))[0] == sandeep.user_id
    assert (await _account_owners(db_session, account))[0] == pravalika.user_id and (await _slots(db_session, second))[0] == pravalika.user_id


async def test_an_sdr_cant_be_the_ae_anywhere(db_session):
    from app.api.v1.endpoints.assignments import AssignRequest, assign_company
    from app.api.v1.endpoints.deals import update_deal
    from app.core.exceptions import ValidationError
    from app.models.deal import DealUpdate

    admin, john, sdr = await _person(db_session, "admin", "Annie"), await _person(db_session, "sales_head", "John"), await _person(db_session, "sdr", "Mahesh")
    (await store.settings_of(db_session)).john_email = john.email.lower()
    account = await make_account(db_session, name="Medweb")
    deal = await make_deal(db_session, account, name="Medweb", stage="demo_done")
    await db_session.commit()
    actor = await _legacy_user(db_session, admin.user_id)
    with pytest.raises(ValidationError, match="An SDR can't be the AE"):
        await update_deal(deal, DealUpdate(assigned_to_id=sdr.user_id), db_session, actor)
    with pytest.raises(ValidationError, match="An SDR can't be the AE"):
        await assign_company(company_id=account, body=AssignRequest(user_id=sdr.user_id, role="ae"), session=db_session, actor=actor, background_tasks=BackgroundTasks(), origin=None)
    with pytest.raises(Unprocessable):
        await dayreview.set_owner(db_session, john, deal, sdr.user_id, NOW)
    assert sdr.user_id not in {person.id for person in await dayreview.owner_choices(db_session)}
    # As the SDR they're fine.
    await update_deal(deal, DealUpdate(sdr_id=sdr.user_id), db_session, actor)
    assert (await _slots(db_session, deal))[1] == sdr.user_id


async def test_set_owner_gives_an_account_with_no_ae_and_its_people_the_same_owner(db_session):
    john, pravalika = await _person(db_session, "sales_head", "John"), await _person(db_session, "ae", "Pravalika")
    (await store.settings_of(db_session)).john_email = john.email.lower()
    account = await make_account(db_session, name="Luminance")
    person = await make_prospect(db_session, account)
    deal = await make_deal(db_session, account, name="Luminance", stage="demo_done")
    other = await make_deal(db_session, account, name="Luminance expansion", stage="demo_scheduled")
    await db_session.commit()
    await dayreview.set_owner(db_session, john, deal, pravalika.user_id, NOW)
    assert (await _account_owners(db_session, account))[0] == pravalika.user_id
    assert (await _slots(db_session, other))[0] == pravalika.user_id
    assert await db_session.scalar(text("SELECT assigned_to_id FROM contacts WHERE id = :id"), {"id": person}) == pravalika.user_id


async def test_someone_who_left_shows_as_former_user_and_their_accounts_need_an_owner(db_session, api):
    admin = await make_user(db_session, role="admin", name="Annie")
    left = await _person(db_session, "ae", "Former", is_active=False)
    account = await make_account(db_session, name="IKS Health", assigned_to_id=left.user_id)
    deal = await make_deal(db_session, account, name="IKS Health", stage="demo_done", assigned_to_id=left.user_id)
    await db_session.commit()
    assert (await record.get_deal(db_session, deal)).owner.name == owners.FORMER
    listed = (await api.get("/api/v2/accounts", params={"ae": "__unassigned__"}, headers=bearer(token_for(admin, "admin")))).json()["items"]
    found = next(row for row in listed if row["id"] == str(account))
    assert found["owner"]["name"] == owners.FORMER


async def test_the_clean_up_clears_a_slot_pointing_at_someone_the_crm_no_longer_has(db_session):
    from gtm.tools import deal_owner_cleanup

    account = await make_account(db_session, name="o9 Solutions")
    deal = await make_deal(db_session, account, name="o9-solutions", stage="closed_lost", sdr_id=uuid.uuid4())
    await db_session.commit()
    said = "\n".join(await deal_owner_cleanup.run(db_session, apply=False))
    assert "o9-solutions | closed_lost | o9 Solutions | SDR: a removed user" in said and "-> empty" in said
    await db_session.rollback()
    await deal_owner_cleanup.run(db_session, apply=True)
    await db_session.commit()
    assert await _slots(db_session, deal) == (None, None) and await _history(db_session, deal) == ["SDR cleared: they're no longer in the CRM"]
