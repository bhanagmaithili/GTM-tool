"""A meeting counts for the deal's AE, else the account's AE, else nobody; the calendar owner and the invite never decide (Rakesh, 14 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.analytics import meeting_counts
from gtm.modules.analytics.facts import deal_facts
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window
from gtm.platform.ownership import credited_ae, why
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_deal, make_user


def test_the_rule_and_its_reason():
    deal_ae, account_ae = object(), object()
    assert credited_ae(deal_ae, account_ae) is deal_ae and credited_ae(None, account_ae) is account_ae and credited_ae(None, None) is None
    assert (why(deal_ae, account_ae), why(None, account_ae), why(None, None)) == ("Deal's AE", "Account's AE (no deal AE)", "Nobody owns it")


async def _meeting(db, *, account, deal, owner, **columns):
    return await insert_row(db, "meetings", title="Call", company_id=account, deal_id=deal, scheduled_at=utc_now_naive() - timedelta(days=1), status="scheduled", is_internal=False,
                            owner_user_id=owner, attendees=[], external_source="manual", manually_linked=False, **columns)


async def test_cloudpay_is_the_deal_aes_not_the_calendar_owners_or_an_invitees(db_session):
    bhavya = await make_user(db_session, role="ae", name="Bhavya")
    sandeep = await make_user(db_session, role="ae", name="Sandeep")
    anand = await make_user(db_session, role="ae", name="Anand")
    cloudpay = await make_account(db_session, name="CloudPay", domain="cloudpay.example", assigned_to_id=bhavya)
    deal = await make_deal(db_session, cloudpay, name="CloudPay - Beacon", stage="demo_scheduled", assigned_to_id=bhavya)
    await _meeting(db_session, account=cloudpay, deal=deal, owner=sandeep)  # on Sandeep's calendar
    alpha = await make_account(db_session, name="Alpha", domain="alpha.example", assigned_to_id=anand)  # no deal: the account's AE
    await _meeting(db_session, account=alpha, deal=None, owner=sandeep)
    orphan = await make_account(db_session, name="Orphan", domain="orphan.example", assigned_to_id=None)  # nobody owns it
    await _meeting(db_session, account=orphan, deal=None, owner=sandeep)
    await db_session.commit()
    stages = await load_stages(db_session)
    now = utc_now_naive()
    got = await meeting_counts.counts(db_session, Window(now - timedelta(days=7), now + timedelta(days=1)), await deal_facts(db_session, stages, reps=[], geographies=set()), stages)
    assert (got[bhavya], got[anand], got[sandeep], got[None]) == (1, 1, 0, 1)


async def test_the_unassigned_meetings_list_holds_exactly_the_meetings_nobody_owns(db_session):
    from app.api.v1.endpoints import analytics

    bhavya = await make_user(db_session, role="ae", name="Bhavya")
    owned = await make_account(db_session, name="Owned", domain="owned.example", assigned_to_id=bhavya)
    orphan = await make_account(db_session, name="Orphan", domain="orphan.example", assigned_to_id=None)
    await _meeting(db_session, account=owned, deal=None, owner=bhavya)
    await _meeting(db_session, account=orphan, deal=None, owner=bhavya)
    await db_session.commit()
    kwargs = dict(window_days=7, geography=[], from_date=None, to_date=None, limit=50, offset=0)
    page = await analytics.sales_activity_drilldown(db_session, None, metric="unassigned_meetings", rep_id=None, **kwargs)
    assert [row.company_name for row in page.rows] == ["Orphan"] and page.rows[0].credit_reason == "Nobody owns it"
    mine = await analytics.sales_activity_drilldown(db_session, None, metric="meetings", rep_id=bhavya, **kwargs)
    assert [row.company_name for row in mine.rows] == ["Owned"]
