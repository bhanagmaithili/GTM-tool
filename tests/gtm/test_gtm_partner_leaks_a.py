"""Audit 14 Nov, group A: Sales and Partnerships hold and attach separately (A5 meeting side, A6 Not a fit / Do not contact).

Every test has a Sales case and a partner case on the same company, so each side is proved to ignore the other."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.services import link_resolver
from gtm.modules.outreach import fit_hold
from gtm.modules.sequences import rules
from gtm.platform import workspace
from tests.gtm.factories import make_account, make_user
from tests.gtm.test_gtm_outreach import email_step, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_partner_outreach import _grant, _partner_company, _partner_rep

pytestmark = pytest.mark.asyncio


async def _shared(session, name: str, *, sales_ae, partner_ae=None, account_status=None, partner_status=None) -> uuid.UUID:
    company = await _partner_company(session, name, ae=partner_ae, sales_ae=sales_ae)
    await session.execute(text("UPDATE companies SET account_status = :s WHERE id = :id"), {"s": account_status, "id": company})
    await session.execute(text("UPDATE company_workspace SET status = :s WHERE company_id = :id"), {"s": partner_status, "id": company})
    return company


async def _as_partner(session, enrollment) -> None:
    await session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE id = :id"), {"id": enrollment.id})


# A6 ---------------------------------------------------------------------------------------------------------------------

async def test_a_sales_not_a_fit_holds_the_sales_campaign_and_not_the_partner_one(db_session):
    rep = await rep_actor(db_session)
    company = await _shared(db_session, "Both", sales_ae=rep.user_id)
    sequence = await sequence_with(db_session, rep, [email_step()])
    sales_one = await enrolled(db_session, rep, sequence, await person(db_session, rep, company, "Sam"))
    partner_one = await enrolled(db_session, rep, sequence, await person(db_session, rep, company, "Pia"))
    await _as_partner(db_session, partner_one)
    await db_session.execute(text("UPDATE companies SET account_status = 'not_a_fit' WHERE id = :id"), {"id": company})

    held = await fit_hold.notes_for(db_session, [sales_one.id, partner_one.id])

    assert sales_one.id in held and "Not a fit" in held[sales_one.id]
    assert partner_one.id not in held


async def test_a_partner_not_a_fit_or_do_not_contact_holds_the_partner_campaign_and_not_the_sales_one(db_session):
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step()])
    for status, words in (("not_a_fit", "Not a fit"), ("dnd", "Do not contact")):
        company = await _shared(db_session, f"Both {status}", sales_ae=rep.user_id, partner_status=status)
        sales_one = await enrolled(db_session, rep, sequence, await person(db_session, rep, company, "Sam"))
        partner_one = await enrolled(db_session, rep, sequence, await person(db_session, rep, company, "Pia"))
        await _as_partner(db_session, partner_one)

        held = await fit_hold.notes_for(db_session, [sales_one.id, partner_one.id])

        assert sales_one.id not in held
        assert words in held[partner_one.id]


async def _check(session, who, contact, *, partner: bool):
    if partner:
        workspace.scope(session, workspace.PARTNER)
    try:
        return (await rules.checks(session, actor_id=who, is_admin=False, prospect_ids=[contact], emails=False, settings={}, reviewed=True))[0]
    finally:
        workspace.scope(session, workspace.SALES)


async def test_enrolling_reads_the_status_of_the_workspace_it_is_in(db_session):
    shahruk = await _partner_rep(db_session)
    sales_rep = await rep_actor(db_session)
    # Sales marked it Not a fit: Sales can't enrol it, Partnerships can.
    fit = await _shared(db_session, "Salesno", sales_ae=sales_rep.user_id, partner_ae=shahruk.user_id, account_status="not_a_fit")
    fit_person = await person(db_session, sales_rep, fit, "Pia", assigned_to_id=sales_rep.user_id)
    assert not (await _check(db_session, sales_rep.user_id, fit_person, partner=False)).ok
    assert (await _check(db_session, shahruk.user_id, fit_person, partner=True)).ok
    # Partnerships marked it Not a fit: Partnerships can't enrol it, Sales can.
    other = await _shared(db_session, "Partnerno", sales_ae=sales_rep.user_id, partner_ae=shahruk.user_id, partner_status="not_a_fit")
    other_person = await person(db_session, sales_rep, other, "Olga", assigned_to_id=sales_rep.user_id)
    assert not (await _check(db_session, shahruk.user_id, other_person, partner=True)).ok
    assert (await _check(db_session, sales_rep.user_id, other_person, partner=False)).ok


async def test_a_sales_do_not_contact_account_still_holds_both_workspaces(db_session):
    shahruk = await _partner_rep(db_session)
    sales_rep = await rep_actor(db_session)
    company = await _shared(db_session, "Dnd", sales_ae=sales_rep.user_id, partner_ae=shahruk.user_id, account_status="dnd")
    contact = await person(db_session, sales_rep, company, "Dee", assigned_to_id=sales_rep.user_id)

    assert not (await _check(db_session, sales_rep.user_id, contact, partner=False)).ok
    assert not (await _check(db_session, shahruk.user_id, contact, partner=True)).ok


# A5 ---------------------------------------------------------------------------------------------------------------------

async def test_a_partner_reps_meeting_on_a_shared_company_stays_in_partnerships_and_a_sales_reps_in_sales(db_session):
    shahruk = await make_user(db_session, role="ae")
    await _grant(db_session, shahruk)
    sales_rep = await make_user(db_session, role="ae")
    stranger = await make_user(db_session, role="ae")  # on neither side of the company
    company = await _partner_company(db_session, "Shared", ae=None, sales_ae=sales_rep)
    await db_session.execute(text("UPDATE companies SET domain = 'shared-co.example' WHERE id = :id"), {"id": company})
    emails = ["buyer@shared-co.example", "rae@beacon.li"]

    assert (await link_resolver.resolve(db_session, emails, owner_id=shahruk)).workspace == workspace.PARTNER
    assert (await link_resolver.resolve(db_session, emails, owner_id=sales_rep)).workspace == workspace.SALES
    assert (await link_resolver.resolve(db_session, emails, owner_id=stranger)).workspace == workspace.SALES
    assert (await link_resolver.resolve(db_session, emails)).workspace == workspace.SALES
