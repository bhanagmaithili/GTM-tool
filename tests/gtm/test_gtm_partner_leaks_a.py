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


# A7 ---------------------------------------------------------------------------------------------------------------------

async def test_a_reply_shows_on_the_my_day_of_the_workspace_of_the_campaign_it_answers(db_session):
    from gtm.modules.myday import sources
    from gtm.platform.clock import local_day
    from tests.gtm.factories import add_activity

    me = await _partner_rep(db_session)
    company = await _shared(db_session, "Shared", sales_ae=me.user_id, partner_ae=me.user_id)
    sequence = await sequence_with(db_session, me, [email_step()])
    sales_person = await person(db_session, me, company, "Sam", sdr_id=me.user_id)
    partner_person = await person(db_session, me, company, "Pia", sdr_id=me.user_id)
    await enrolled(db_session, me, sequence, sales_person)
    await _as_partner(db_session, await enrolled(db_session, me, sequence, partner_person))
    for contact in (sales_person, partner_person):
        await add_activity(db_session, type="linkedin", medium="linkedin", contact_id=contact, content="Yes please", metadata={"event_type": "reply_received"})
    day = local_day(None)

    assert [row.prospect.id for row in await sources.replies(db_session, me.user_id, day)] == [sales_person]
    workspace.scope(db_session, workspace.PARTNER)
    assert [row.prospect.id for row in await sources.replies(db_session, me.user_id, day)] == [partner_person]


async def test_the_prospect_sequences_card_lists_the_campaigns_of_its_own_workspace(db_session):
    from gtm.modules.sequences import views

    me = await _partner_rep(db_session)
    company = await _shared(db_session, "Shared", sales_ae=me.user_id, partner_ae=me.user_id)
    sales_sequence = await sequence_with(db_session, me, [email_step()], name="Sales one")
    partner_sequence = await sequence_with(db_session, me, [email_step()], name="Partner one")
    contact = await person(db_session, me, company, "Sam", sdr_id=me.user_id)
    first = await enrolled(db_session, me, sales_sequence, contact)
    first.status = "stopped"
    await db_session.flush()
    second = await enrolled(db_session, me, partner_sequence, contact)
    await _as_partner(db_session, second)

    card = await views.prospect(db_session, me, contact)
    assert card.current is None and [row.sequence_name for row in card.past] == ["Sales one"]
    workspace.scope(db_session, workspace.PARTNER)
    card = await views.prospect(db_session, me, contact)
    assert card.current.sequence_name == "Partner one" and card.past == []


async def test_a_reps_activity_history_keeps_to_the_workspace_it_is_read_in(api, db_session):
    from tests.gtm.factories import add_activity, bearer, make_prospect, token_for

    me = await _partner_rep(db_session)
    sales_company = await make_account(db_session, name="Salesco", domain="salesco.example", assigned_to_id=me.user_id)
    partner_company = await _partner_company(db_session, "Partnerco", ae=me.user_id)
    sales_person = await make_prospect(db_session, sales_company, first_name="Sam")
    partner_person = await make_prospect(db_session, partner_company, first_name="Pia")
    for contact in (sales_person, partner_person):
        await add_activity(db_session, type="call", medium="call", contact_id=contact, created_by_id=me.user_id)
    headers = bearer(token_for(me.user_id, "ae"))

    async def names(extra):
        page = (await api.get(f"/api/v2/timeline/reps/{me.user_id}", params={"last_days": 7}, headers={**headers, **extra})).json()
        return sorted(item["account"]["name"] for item in page["items"])

    assert await names({}) == ["Salesco"]
    assert await names({workspace.HEADER: "partner"}) == ["Partnerco"]


async def test_a_sales_campaign_to_a_shared_companys_people_does_not_finish_a_partnerships_start_card(db_session):
    from tests.gtm.test_gtm_partner_start_sweep import NOW as START_NOW, _open, _partner
    from gtm.modules.outreach import campaign, partner_starts
    from gtm.modules.sequences.models import EnrollmentRecord
    from tests.gtm.factories import make_prospect

    ae = await make_user(db_session)
    company = await _partner(db_session, ae=ae)
    contact = await make_prospect(db_session, company, prospect_status="ready", do_not_contact=False)
    assert await partner_starts.sweep(db_session, START_NOW) == 1
    sequence = await sequence_with(db_session, await rep_actor(db_session), [email_step()], name="Sales")
    in_sales = EnrollmentRecord(id=uuid.uuid4(), contact_id=contact, sequence_id=sequence, workspace="sales", enrolled_by=ae, sender_id=ae, enrolled_at=START_NOW, status="active")
    db_session.add(in_sales)
    await db_session.flush()

    assert await campaign.close_done(db_session, START_NOW) == 0 and len(await _open(db_session)) == 1
    in_sales.workspace = "partner"
    await db_session.flush()
    assert await campaign.close_done(db_session, START_NOW) == 1 and await _open(db_session) == []


# A10 --------------------------------------------------------------------------------------------------------------------

async def test_the_legacy_company_and_contact_lists_keep_to_their_workspace(db_session):
    from sqlalchemy import select

    from app.api.v1.endpoints.companies import list_companies
    from app.core.dependencies import PaginationParams
    from app.models.user import User
    from app.repositories.contact import ContactRepository
    from tests.gtm.factories import make_prospect

    admin = await make_user(db_session, role="admin")
    user = await db_session.scalar(select(User).where(User.id == admin))
    sales_company = await make_account(db_session, name="Salesco", domain="salesco-v1.example", assigned_to_id=admin)
    partner_company = await _partner_company(db_session, "Partnerco")
    await make_prospect(db_session, sales_company, first_name="Sam", last_name="Seller")
    await make_prospect(db_session, partner_company, first_name="Pia", last_name="Partner")

    async def companies() -> list[str]:
        page = await list_companies(db_session, user, PaginationParams(skip=0, limit=100), None, None)
        return [row.name for row in page.items]

    async def people() -> list[str]:
        rows, _total = await ContactRepository(db_session).list_with_company_name(restrict_to_role="admin", restrict_to_owner_id=None, skip=0, limit=100)
        return [row.first_name for row in rows]

    assert await companies() == ["Salesco"] and await people() == ["Sam"]
    workspace.scope(db_session, workspace.PARTNER)
    assert await companies() == ["Partnerco"] and await people() == ["Pia"]


async def test_partner_sourcing_known_domains_and_voice_comments_need_working_in_partnerships(db_session):
    from fastapi import HTTPException
    from sqlalchemy import select

    from app.api.v1.endpoints.sourcing import known_domains
    from app.models.user import User

    reviewer = await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'review_partner_sourcing', true)"), {"id": reviewer})
    both = await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'review_partner_sourcing', true), (:id, 'partner_workspace', true)"), {"id": both})
    sales_only = await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'review_sales_sourcing', true)"), {"id": sales_only})

    async def asking(user_id, section):
        user = await db_session.scalar(select(User).where(User.id == user_id))
        try:
            await known_domains(section, db_session, user)
        except HTTPException as refused:
            return refused.status_code
        return 200

    assert await asking(reviewer, "partner") == 403
    assert await asking(both, "partner") == 200
    assert await asking(sales_only, "sales") == 200  # Sales unchanged
    assert await asking(both, "sales") == 403
