"""Spec 48.6 and 48.7: what one rep's Sales Navigator finds reaches the account's AE and SDR, and sync waits for a Sales Navigator page."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.intent import watchlist
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import engage
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.watchtower import config, signals
from gtm.modules.watchtower.models import SalesNavPersonRecord
from gtm.modules.watchtower.schemas import IncomingSignal, SalesNavPersonChange, SignalsBody
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user

NOW = datetime(2026, 11, 4, 12, 0)
DANA = "https://www.linkedin.com/in/dana-lee/"


async def _pair(session):
    ae, sdr = await make_user(session, role="ae", name="Ari Ae"), await make_user(session, role="sdr", name="Sam Sdr")
    account = await make_account(session, name="Kyriba", domain=f"k{uuid.uuid4().hex[:6]}.com", assigned_to_id=ae, sdr_id=sdr)
    await make_deal(session, account, stage="demo_done", assigned_to_id=ae, sdr_id=sdr)
    await make_prospect(session, account, first_name="Dana", linkedin_url=DANA)
    await watchlist.reconcile(session, NOW)
    return ae, sdr, account


async def _sync(session, rep, *alerts: dict):
    await config.config_for(session, rep, None, NOW, seen=True)
    body = SignalsBody(run_id="r", signals=[IncomingSignal(**{"key": "a1", "person": "Dana Lee", "person_url": DANA, "company": "Kyriba", "captured_at": "2026-11-04T09:00:00Z", **alert}) for alert in alerts])
    return await signals.take_in(session, rep, body, "watchtower/0.3.6", NOW)


async def _engage(session, user):
    return (await engage.mine(session, user, NOW)).engage


async def test_a_post_the_sdr_caught_is_on_both_reps_engage_lists_and_each_closes_their_own(db_session):
    ae, sdr, account = await _pair(db_session)
    assert (await _sync(db_session, sdr, {"type": "post", "detail": "We're hiring three implementation leads", "post_url": "https://linkedin.com/feed/update/1"})).stored == 1
    mine, theirs = await _engage(db_session, sdr), await _engage(db_session, ae)
    assert len(mine) == len(theirs) == 1
    item = theirs[0]
    assert (item.route, item.kind, item.person_name, item.post_url, item.account.name) == ("salesnav", "post", "Dana Lee", "https://linkedin.com/feed/update/1", "Kyriba")
    assert item.why.startswith("Dana Lee at Kyriba posted.") and "implementation leads" in item.why and item.engage_angle
    await engage.done_by_hand(db_session, ae, item.id, NOW)
    assert await _engage(db_session, ae) == [] and len(await _engage(db_session, sdr)) == 1


async def test_someone_who_owns_neither_role_still_gets_it_to_the_ae_and_sdr(db_session):
    ae, sdr, _ = await _pair(db_session)
    outsider = await make_user(db_session, role="ae", name="Olly Other")
    await _sync(db_session, outsider, {"type": "job_change", "detail": "Now VP Services"})
    owners = set((await db_session.scalars(select(EngageItemRecord.user_id))).all())
    assert owners == {ae, sdr}
    assert (await _engage(db_session, ae))[0].kind == "profile"


async def test_a_saved_or_viewed_lead_is_on_the_timeline_only(db_session):
    ae, _, account = await _pair(db_session)
    await _sync(db_session, ae, {"type": "profile_view", "key": "v1"}, {"type": "other", "key": "s1"})
    assert len((await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.company_id == account))).all()) == 2
    assert (await db_session.scalars(select(EngageItemRecord))).all() == []


async def test_both_reps_reading_one_alert_leave_one_signal_and_one_item_each(db_session):
    ae, sdr, account = await _pair(db_session)
    await _sync(db_session, sdr, {"type": "post", "post_url": "https://linkedin.com/feed/update/2"})
    again = await _sync(db_session, ae, {"type": "post", "post_url": "https://linkedin.com/feed/update/2"})
    assert (again.stored, again.duplicates) == (0, 1)
    assert len((await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.company_id == account))).all()) == 1
    assert len((await db_session.scalars(select(EngageItemRecord))).all()) == 2


async def test_sync_waits_for_a_salesnav_page_and_an_admins_off_still_wins(db_session):
    rep = await make_user(db_session, role="ae")
    assert (await config.config_for(db_session, rep, "watchtower/0.3.6", NOW)).enabled is False
    body = SignalsBody(run_id="r", signals=[IncomingSignal(type="news", key="n1", company="Nowhere")])
    assert (await signals.take_in(db_session, rep, body, None, NOW)).disabled
    assert (await config.config_for(db_session, rep, None, NOW, seen=True)).enabled is True
    assert (await db_session.get(SalesNavPersonRecord, rep)).salesnav_seen_at == NOW
    await config.save_person(db_session, rep, SalesNavPersonChange(enabled=False), NOW)
    assert (await config.config_for(db_session, rep, None, NOW, seen=True)).enabled is False


async def test_the_partnerships_teams_sales_navigator_never_syncs_for_now(db_session):
    """Rakesh 4 Nov: sales reps only, so a partner rep's seen=1 doesn't switch their sync on."""
    from sqlalchemy import text

    partner = await make_user(db_session, role="ae")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    assert (await config.config_for(db_session, partner, None, NOW, seen=True)).enabled is False
    body = SignalsBody(run_id="r", signals=[IncomingSignal(type="news", key="n1", company="Nowhere")])
    assert (await signals.take_in(db_session, partner, body, None, NOW)).disabled
    lead = await make_user(db_session, role="sales_head")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": lead})
    assert (await config.config_for(db_session, lead, None, NOW, seen=True)).enabled is True  # Someone leading sales still syncs.


async def test_open_profile_is_only_ever_a_linkedin_in_page_and_never_a_sales_navigator_address(db_session):
    """5 Nov 2026: the button said Open profile and went to linkedin.com/sales/lead/..."""
    ae, sdr, _ = await _pair(db_session)
    lead = "https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH"
    await _sync(db_session, sdr, {"key": "lead", "type": "job_change", "detail": "Now VP Services", "person_url": lead}, {"key": "public", "type": "promotion", "detail": "Promoted", "person_url": DANA})
    rows = {row.person_url: row for row in await _engage(db_session, ae)}
    # A Sales Navigator address stays the Open link; the profile is Dana's own page, from the prospect we already have.
    assert rows[lead].profile_url == DANA and rows[lead].person_url == lead
    assert rows[DANA].profile_url == DANA


async def test_no_profile_is_offered_when_none_is_known(db_session):
    ae, sdr, account = await _pair(db_session)
    lead = "https://www.linkedin.com/sales/lead/ACwAAB999,NAME_SEARCH"
    await _sync(db_session, sdr, {"key": "unknown", "type": "job_change", "detail": "Now VP Services", "person": "Pat Unknown", "person_url": lead})
    [row] = [one for one in await _engage(db_session, ae) if one.person_url == lead]
    assert row.profile_url is None and row.company_page_url is None
