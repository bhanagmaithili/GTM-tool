"""A lead approver hands Marketing Inbound accounts to an SDR from the Hand-off list; nobody else gains the right, and no other account is reachable."""
from __future__ import annotations

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api.v1.endpoints import assignments as a
from app.models.user import User
from gtm.modules.intake.routing import DEFAULT_HOURS, RoutingRecord
from tests.gtm.factories import make_account, make_user

pytestmark = pytest.mark.asyncio


async def _world(db_session):
    approver = await make_user(db_session, role="ae", name="Annie Approver")
    plain = await make_user(db_session, role="ae", name="Plain Ae")
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    db_session.add(RoutingRecord(id=1, approver_ids=[approver], members=[], default_hours=dict(DEFAULT_HOURS), us_countries=["United States"], pickup_hours=4, escalate_hours=1, pickup_rule_on=False, last_pick={}))
    loose = await make_account(db_session, name="Loose Marketing", lead_origin="marketing")
    regular = await make_account(db_session, name="Regular Sales Co")
    await db_session.flush()
    return await db_session.get(User, approver), await db_session.get(User, plain), sdr, loose, regular


async def _assign(db_session, actor, ids, sdr):
    return await a.bulk_assign_companies(a.BulkAssignRequest(ids=ids, user_id=sdr, role="sdr"), db_session, actor, BackgroundTasks(), origin="marketing")


async def test_an_approver_assigns_a_marketing_account_but_never_a_regular_one(db_session):
    approver, _, sdr, loose, regular = await _world(db_session)
    result = await _assign(db_session, approver, [loose, regular], sdr)
    await db_session.refresh(await db_session.get(a.Company, loose))
    assert (await db_session.get(a.Company, loose)).sdr_id == sdr
    assert (await db_session.get(a.Company, regular)).sdr_id is None  # a regular account is out of reach: skipped
    assert result["updated"] == 1 and result["skipped"] == 1


async def test_someone_who_is_not_an_approver_is_still_refused(db_session):
    _, plain, sdr, loose, _ = await _world(db_session)
    with pytest.raises(HTTPException) as refused:
        await _assign(db_session, plain, [loose], sdr)
    assert refused.value.status_code == 403
    assert (await db_session.get(a.Company, loose)).sdr_id is None


async def test_an_approver_gets_nothing_outside_marketing_inbound_requests(db_session):
    approver, _, sdr, loose, _ = await _world(db_session)
    with pytest.raises(HTTPException) as refused:
        await a.bulk_assign_companies(a.BulkAssignRequest(ids=[loose], user_id=sdr, role="sdr"), db_session, approver, BackgroundTasks(), origin=None)
    assert refused.value.status_code == 403
