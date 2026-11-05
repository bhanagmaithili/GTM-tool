"""The Prospecting tab's start-campaign cards (Rakesh, 5 Nov 2026): Instantly's "pushed" holds nobody back, a card with nothing to start isn't shown, and a card whose
people are all in a campaign closes."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.outreach import campaign
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.sequences import enroll as enroll_module, rules
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, now, open_tasks, person, rep_actor, sequence_with
from gtm.modules.outreach import settings as outreach_settings


async def _assigned(session, rep, name: str, *people: str, **fields):
    """An account just assigned to the rep, with these ready people (a first name each)."""
    company = await company_for(session, rep, name=name)
    ids = [await person(session, rep, company, first, role="champion", **fields) for first in people]
    row = SourcingAccountRecord(section="sales", motion="M1", domain=f"{name.lower()}.com", company_name=name, status="assigned", company_id=company, assigned_ae_id=rep.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    session.add(row)
    await session.flush()
    await campaign.on_assigned(session, row, now())
    return company, ids


async def test_instantly_pushed_holds_nobody_back_but_the_other_instantly_states_still_do(db_session):
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    pushed = await person(db_session, rep, company, "Pat", instantly_status="pushed")
    unsubscribed = await person(db_session, rep, company, "Uma", instantly_status="unsubscribed")
    found = {check.prospect_id: check for check in await enroll_module.check(db_session, rep, sequence, [pushed, unsubscribed])}
    assert found[pushed].ok is True
    assert found[unsubscribed].ok is False and found[unsubscribed].reason == rules.stops.REASONS["unsubscribed"]


async def test_a_card_with_nobody_to_start_isnt_shown_and_the_count_says_how_many_wait_on_prospecting(db_session):
    rep = await rep_actor(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    await _assigned(db_session, rep, "Nobody Yet")
    ready, _ = await _assigned(db_session, rep, "Has People", "Dana")
    shown, waiting = await campaign.starts_for(db_session, rep, rep.user_id)
    assert [card.company_name for card in shown] == ["Has People"] and waiting == 1
    # Its task is still open, so it comes back once prospecting finds someone.
    assert len(await open_tasks(db_session, "start_campaign")) == 2


async def test_a_card_whose_people_are_all_in_a_campaign_is_hidden_and_closes(db_session):
    rep = await rep_actor(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    sequence = await sequence_with(db_session, rep, [email_step()])
    _, [dana, lee] = await _assigned(db_session, rep, "Almost", "Dana", "Lee")
    await enroll_module.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[dana]))
    shown, _ = await campaign.starts_for(db_session, rep, rep.user_id)
    # One left to start: the card shows, with Dana named and why she can't.
    [card] = shown
    assert {contact.id: contact.ok for contact in card.contacts} == {dana: False, lee: True}
    assert await campaign.close_done(db_session, now()) == 0
    await enroll_module.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[lee]))
    shown, waiting = await campaign.starts_for(db_session, rep, rep.user_id)
    assert shown == [] and waiting == 0
    assert await campaign.close_done(db_session, now()) == 1
    assert await open_tasks(db_session, "start_campaign") == []
    assert (await db_session.execute(select(tasks.c.status).where(tasks.c.recommended_action == "start_campaign"))).scalars().all() == ["completed"]
