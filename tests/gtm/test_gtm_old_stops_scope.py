"""The two older account-wide stops (a meeting, or a new deal, at the account ends everyone's campaign there) and the stage rule that replaces them.

While Sales' rule is on, they give way only where that rule decides instead: a Sales campaign and a Sales meeting or deal. From 09:26 IST on 21 Nov 2026 the
switch had lifted them for every workspace's campaigns, so a Partnerships or Marketing campaign no longer ended on a meeting or a deal at its account."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import insert_row, make_account, make_deal
from tests.gtm.test_gtm_outreach import email_step, enrolled, now, person, rep_actor, sequence_with

LATER = timedelta(minutes=5)


async def _switch(session, **keys: bool) -> None:
    await session.execute(text("INSERT INTO sequence_settings (id, settings, updated_at) VALUES (1, '{}'::jsonb, now()) ON CONFLICT (id) DO NOTHING"))
    for key, on in keys.items():
        await session.execute(text("UPDATE sequence_settings SET settings = jsonb_set(jsonb_set(settings, '{outreach}', coalesce(settings->'outreach', '{}'::jsonb)), ARRAY['outreach', :key], to_jsonb(CAST(:on AS boolean))) WHERE id = 1"), {"key": key, "on": on})
    session.expire_all()


async def _campaign(session, side: str):
    """Someone in a campaign of ``side``, at an account of their own."""
    rep = await rep_actor(session)
    account = await make_account(session, name=f"{side.title()} Stop Co", domain=f"{side}stop.example", assigned_to_id=rep.user_id)
    row = await enrolled(session, rep, await sequence_with(session, rep, [email_step(), email_step(2)], name=f"{side} outbound"), await person(session, rep, account, "Dana"))
    await session.execute(text("UPDATE enrollments SET workspace = :side WHERE id = :id"), {"side": side, "id": row.id})
    await session.flush()
    return row.id


async def _company(session, enrollment_id):
    return await session.scalar(text("SELECT c.company_id FROM contacts c JOIN enrollments e ON e.contact_id = c.id WHERE e.id = :id"), {"id": enrollment_id})


async def _meeting(session, enrollment, side: str) -> None:
    await insert_row(session, "meetings", title="Intro call", company_id=await _company(session, enrollment), scheduled_at=now() + timedelta(days=2), created_at=now() + LATER, workspace=side, is_internal=False, manually_linked=False)


async def _deal(session, enrollment, side: str) -> None:
    await make_deal(session, await _company(session, enrollment), name="New deal", stage="discovery_scheduled" if side == "sales" else "p_identified", workspace=side, created_at=now() + LATER)


async def _stop(session, enrollment_id) -> str | None:
    enrollment = await session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.id == enrollment_id).execution_options(populate_existing=True))
    return await rules.stop_now(session, enrollment, await engine.settings(session))


@pytest.mark.parametrize("make,reason", [(_meeting, "meeting_booked"), (_deal, "deal_opened")])
async def test_with_sales_rule_on_only_a_sales_campaign_and_a_sales_meeting_or_deal_give_way(db_session, make, reason):
    sales, partner, marketing = [await _campaign(db_session, side) for side in ("sales", "partner", "marketing")]
    for enrollment, side in ((sales, "sales"), (partner, "partner"), (marketing, "marketing")):
        await make(db_session, enrollment, side)
    # Off: the older stop ends all three, as it always did.
    assert [await _stop(db_session, one) for one in (sales, partner, marketing)] == [reason] * 3

    await _switch(db_session, pause_on_demo=True)  # as in production since 21 Nov

    # Sales' campaign is the stage rule's now. A Partnerships and a Marketing campaign still end on a meeting or a deal at their account.
    assert [await _stop(db_session, one) for one in (sales, partner, marketing)] == [None, reason, reason]


@pytest.mark.parametrize("make,reason", [(_meeting, "meeting_booked"), (_deal, "deal_opened")])
async def test_another_workspaces_meeting_or_deal_still_ends_a_sales_campaign_while_the_rule_is_on(db_session, make, reason):
    """Sales' rule reads Sales deals only, so a Partnerships meeting or deal at the account is not something it decides: the older stop still does."""
    sales = await _campaign(db_session, "sales")
    await make(db_session, sales, "partner")
    await _switch(db_session, pause_on_demo=True)

    assert await _stop(db_session, sales) == reason


async def test_partnerships_own_switch_lifts_them_for_partnerships_campaigns_and_partner_deals_only(db_session):
    """For when Partnerships' own rule is turned on: the same narrowing, by its own switch, and Sales' campaigns are not touched by it."""
    sales, partner = await _campaign(db_session, "sales"), await _campaign(db_session, "partner")
    await _deal(db_session, sales, "sales")
    await _deal(db_session, partner, "partner")
    await _switch(db_session, pause_on_partner_stage=True)

    assert [await _stop(db_session, one) for one in (sales, partner)] == ["deal_opened", None]
    # A Sales deal at the partner campaign's account still ends it: Partnerships' rule doesn't read Sales deals.
    await _deal(db_session, partner, "sales")
    assert await _stop(db_session, partner) == "deal_opened"
