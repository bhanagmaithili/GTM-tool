"""Partnerships gap 8: a rep who works both workspaces sees, on each Review & send page, only that workspace's reply decisions,
paused campaigns and account holds (they were unfiltered, so each page showed both)."""
from __future__ import annotations

import uuid

from gtm.modules.outreach import holds, page, pauses, replies, system_tasks
from gtm.modules.outreach.schemas import PauseBody
from gtm.modules.outreach.vocabulary import REPLY_KEY
from gtm.platform import workspace
from gtm.platform.auth import Actor
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_outreach import email_step, enrolled, person, rep_actor, sequence_with, soon
from tests.gtm.test_gtm_partner_outreach import _grant, _partner_company

WHY = "They're restructuring until January, so nothing for now."


async def _side(session, rep: Actor, company: uuid.UUID, first: str, now):
    """One campaign in the current workspace for a person at ``company``, with a reply to decide, then paused, and the account held."""
    contact = await person(session, rep, company, first, assigned_to_id=None)
    enrollment = await enrolled(session, rep, await sequence_with(session, rep, [email_step()], name=f"{first} campaign"), contact)
    body = PauseBody(reason="account_on_hold", comment=WHY)
    await pauses.pause_one(session, rep, enrollment.id, body, now)
    await system_tasks.add(
        session, action="pause_campaign", title=f"Reply from {first}", description=None, entity_type="contact", entity_id=contact, assigned_to=rep.user_id, payload={"category": "question", "summary": f"{first} asked something"},
        system_key=f"{REPLY_KEY}{uuid.uuid4()}", now=now, enrollment_id=enrollment.id,
    )
    await holds.place(session, rep, company, body, now, review="approved", batch_id=uuid.uuid4())
    await session.flush()
    return contact


async def _shown(session, rep: Actor, now):
    view = await page.build(session, rep, None, None, now)
    return {"replies": {item.contact_name for item in view.reply_decisions}, "paused": {item.contact_name for item in view.paused}, "holds": {item.company_name for item in view.holds}}


async def test_a_rep_in_both_workspaces_sees_each_workspaces_decisions_pauses_and_holds_only_on_its_own_page(db_session):
    now = soon()
    rep = await rep_actor(db_session)
    await _grant(db_session, rep.user_id)
    rep = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role="ae", capabilities=frozenset({workspace.CAPABILITY}))
    sales_company = await make_account(db_session, name="Acme", domain="acme-gap8.com", assigned_to_id=rep.user_id)
    partner_company = await _partner_company(db_session, "Infosys", ae=rep.user_id)

    await _side(db_session, rep, sales_company, "Sam", now)
    workspace.scope(db_session, workspace.PARTNER)
    await _side(db_session, rep, partner_company, "Pia", now)

    # Partnerships page (the session is still in Partnerships): only the partner ones.
    assert await _shown(db_session, rep, now) == {"replies": {"Pia Lee"}, "paused": {"Pia Lee"}, "holds": {"Infosys"}}
    workspace.scope(db_session, workspace.SALES)
    assert await _shown(db_session, rep, now) == {"replies": {"Sam Lee"}, "paused": {"Sam Lee"}, "holds": {"Acme"}}
    # The lists themselves, not only the page built from them.
    assert [item.contact_name for item in await replies.for_rep(db_session, rep.user_id)] == ["Sam Lee"]
    assert [item.contact_name for item in await pauses.open_for_rep(db_session, rep.user_id)] == ["Sam Lee"]
    assert [name for _hold, name in await holds.open_for(db_session, rep.user_id, now.date())] == ["Acme"]


async def test_a_hold_on_an_account_both_workspaces_work_shows_in_both(db_session):
    now = soon()
    rep = await rep_actor(db_session)
    both = await _partner_company(db_session, "Devsinc", ae=rep.user_id, sales_ae=rep.user_id)
    await holds.place(db_session, rep, both, PauseBody(reason="account_on_hold", comment=WHY), now, review="approved", batch_id=uuid.uuid4())
    await db_session.flush()
    for side in (workspace.SALES, workspace.PARTNER):
        workspace.scope(db_session, side)
        assert [name for _hold, name in await holds.open_for(db_session, rep.user_id, now.date())] == ["Devsinc"]
