"""Partnerships' own bell and Engage list (13 Nov 2026): a reply to a partner campaign and a 'Not found on LinkedIn' alert land in the Partnerships bell for the
partnerships team, and a signal on an account only Partnerships works makes an Engage on LinkedIn item for its partner AE."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.services import reply_alerts
from gtm.modules.dealcycle import tell
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_user
from tests.gtm.test_gtm_outreach import company_for, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_outreach import email_step

pytestmark = pytest.mark.asyncio


async def _partnerships(session, user_id) -> None:
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id})


async def _bells(session, user_id, kind: str):
    return list((await session.execute(text("SELECT workspace FROM notifications WHERE user_id = :u AND type = :k"), {"u": user_id, "k": kind})).scalars())


async def _reply_to(session, rep, *, side: str, partner: bool):
    company = await company_for(session, rep, name=f"Co{uuid.uuid4().hex[:4]}")
    contact = await person(session, rep, company, "Dana")
    sequence = await sequence_with(session, rep, [email_step(1)], name="Campaign")
    await enrolled(session, rep, sequence, contact)
    await session.execute(text("UPDATE enrollments SET workspace = :w WHERE contact_id = :c"), {"w": side, "c": contact})
    await session.execute(text("UPDATE contacts SET assigned_to_id = :u WHERE id = :c"), {"u": rep.user_id, "c": contact})
    if partner:
        await _partnerships(session, rep.user_id)
    await session.flush()
    return contact


async def test_a_reply_to_a_partner_campaign_alerts_the_partnerships_bell_for_the_partnerships_team(db_session):
    rep = await rep_actor(db_session)
    contact = await _reply_to(db_session, rep, side="partner", partner=True)
    assert await reply_alerts.tell_about_reply(db_session, contact_id=contact, received_by=None, key="k1", subject="Re: hi", text="Yes") == 1
    assert await _bells(db_session, rep.user_id, "reply_received") == ["partner"]


async def test_a_reply_to_a_sales_campaign_or_to_someone_outside_the_team_stays_in_sales(db_session):
    rep = await rep_actor(db_session)
    sales = await _reply_to(db_session, rep, side="sales", partner=True)
    await reply_alerts.tell_about_reply(db_session, contact_id=sales, received_by=None, key="k2", text="Yes")
    other = await rep_actor(db_session)
    outside = await _reply_to(db_session, other, side="partner", partner=False)  # not given Partnerships: it could not see its own bell there
    await reply_alerts.tell_about_reply(db_session, contact_id=outside, received_by=None, key="k3", text="Yes")
    assert await _bells(db_session, rep.user_id, "reply_received") == ["sales"]
    assert await _bells(db_session, other.user_id, "reply_received") == ["sales"]


async def test_not_found_on_linkedin_bell_takes_the_steps_workspace(db_session):
    rep = await make_user(db_session, role="ae")
    await tell.bell(db_session, rep, "linkedin_not_found", "Not found on LinkedIn", "note", None, utc_now_naive(), dedupe="nf:1", side="partner")
    await tell.bell(db_session, rep, "linkedin_not_found", "Not found on LinkedIn", "note", None, utc_now_naive(), dedupe="nf:2")
    assert sorted(await _bells(db_session, rep, "linkedin_not_found")) == ["partner", "sales"]


async def test_a_sales_navigator_signal_on_a_partner_only_account_makes_an_engage_item_for_its_partner_ae(db_session):
    from tests.gtm.test_gtm_signals_partner import alert, partner_account, sent

    account, anandraj = await partner_account(db_session)
    await sent(db_session, alert(strength="strong", type="post", post_url="https://linkedin.com/feed/update/1", detail="Hiring"))
    items = (await db_session.scalars(select(EngageItemRecord))).all()
    assert [(i.user_id, i.company_id, i.route) for i in items] == [(anandraj, account, "salesnav")]


async def test_a_sales_owned_account_still_makes_its_engage_items_for_its_sales_owners_only(db_session):
    from tests.gtm.test_gtm_signals_partner import alert, sent

    ae, partner_ae = await make_user(db_session, role="ae"), await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Hitachi Vantara", domain="hitachivantara.com", assigned_to_id=ae)
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :c, 'partner', :ae, now(), now())"), {"id": uuid.uuid4(), "c": account, "ae": partner_ae})
    await sent(db_session, alert(strength="strong", type="post", post_url="https://linkedin.com/feed/update/2", detail="Hiring"))
    assert {i.user_id for i in (await db_session.scalars(select(EngageItemRecord))).all()} == {ae}
