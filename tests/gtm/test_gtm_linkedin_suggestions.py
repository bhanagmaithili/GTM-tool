"""LinkedIn rows matched by learned address and tolerant name, and the ones that are not certain become "Is this them?" suggestions (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import suggestions, watching
from gtm.modules.linkedin_send.matcher import Matcher
from gtm.modules.linkedin_send.read_schemas import ConnectionRow, ConnectionsBody, MonitorBody, MonitorConversation, SweepBody, SweepInvite
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.factories import make_account, make_prospect, make_user
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _acme, _no_address, _status

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
MEMBER = "https://www.linkedin.com/in/ACoAAB1234567890abcdef"


async def _rows(session, sql: str):
    return (await session.execute(text(sql))).all()


async def _dana(session, rep, *, address=None, company_name=True):
    """A step for the rep's own Dana Lee, with no address of her own, at Acme Payroll."""
    step = await _campaign_step(session, rep, "Dana")
    contact = await _no_address(session, step, address=address)
    if company_name:
        await _acme(session, contact)
    return step, contact


async def _sweep(session, rep, *, url="https://www.linkedin.com/in/dana-lee-123", name="Dana Lee", headline="VP at Acme Payroll", days=1):
    return await watching.sweep(session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), invites=[SweepInvite(linkedin_url=url, person_name=name, headline=headline, sent_days_ago=days)]), WORKING)


async def test_a_tolerant_name_with_the_company_matches_the_reps_own_person_and_a_member_id_is_learned(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    matcher = Matcher(db_session, rep.user_id)
    await matcher.prime([MEMBER], ["member_id"])

    found = await matcher.find(MEMBER, "Dr. Dána M. Lee, MBA 🚀", "VP Services at Acme Payroll, Inc.", "member_id")

    assert found == contact.id
    assert await _rows(db_session, "SELECT address_key, kind, contact_id FROM linkedin_learned_address") == [("/in/acoaab1234567890abcdef", "member_id", contact.id)]
    later = Matcher(db_session, rep.user_id)
    await later.prime([MEMBER], ["member_id"])
    assert await later.find(MEMBER, "Someone Else Entirely", None, "member_id") == contact.id  # by the learned address now


async def test_a_nickname_matches_only_with_the_company_and_an_initial_too(db_session):
    rep = await rep_actor(db_session)
    step = await _campaign_step(db_session, rep, "Robert")
    contact = await _no_address(db_session, step, address=None)
    contact.first_name, contact.last_name = "Robert", "Wells"
    await _acme(db_session, contact)
    matcher = Matcher(db_session, rep.user_id)
    assert await matcher.find("https://www.linkedin.com/in/bob-w", "Bob Wells", "Sales at Elsewhere") is None
    assert await matcher.find("https://www.linkedin.com/in/bob-w", "Bob Wells", "Sales at Acme Payroll") == contact.id
    assert await Matcher(db_session, rep.user_id).find("https://www.linkedin.com/in/r-w", "R. Wells", "Sales at Acme Payroll") == contact.id


async def test_the_same_name_at_another_company_is_not_matched_and_is_only_a_suggestion_to_confirm(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)

    done = await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")

    assert (done.matched, done.dropped, done.confirmed) == (0, 1, 0) and await _status(db_session, step.id) == "draft"
    [row] = await _rows(db_session, "SELECT contact_id, address_key, kind, status FROM linkedin_suggestion")
    assert row == (contact.id, "/in/dana-lee-123", "invite", "pending")


async def test_two_of_the_reps_people_who_could_fit_are_never_guessed_each_becomes_a_suggestion(db_session):
    rep = await rep_actor(db_session)
    (one, first), (two, second) = await _dana(db_session, rep), await _dana(db_session, rep)

    done = await _sweep(db_session, rep)

    assert (done.matched, done.dropped) == (0, 1) and (await _status(db_session, one.id), await _status(db_session, two.id)) == ("draft", "draft")
    assert {row[0] for row in await _rows(db_session, "SELECT contact_id FROM linkedin_suggestion")} == {first.id, second.id}


async def test_a_prospect_outside_the_reps_people_is_a_suggestion_and_never_matched(db_session):
    rep = await rep_actor(db_session)
    other = await make_user(db_session, role="ae", name="Someone Else", email=f"x.{uuid.uuid4().hex[:6]}@beacon.li")
    account = await make_account(db_session, name="Northwind Traders", domain=f"nw{uuid.uuid4().hex[:4]}.com", assigned_to_id=other)
    outsider = await make_prospect(db_session, account, first_name="Mike", last_name="Stone", assigned_to_id=other)

    done = await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), connections=[
        ConnectionRow(linkedin_url="https://www.linkedin.com/in/michael-stone-9", person_name="Michael Stone", headline="CFO at Northwind Traders", connected_label="3 days ago"),
        ConnectionRow(linkedin_url="https://www.linkedin.com/in/jo", person_name="Jo Nobody", headline="Pilot at Northwind Traders")]), WORKING)  # fmt: skip

    assert (done.matched, done.dropped) == (0, 2)
    [row] = await _rows(db_session, "SELECT contact_id, kind, status FROM linkedin_suggestion")
    assert row == (outsider, "connected", "pending")
    mine = await suggestions.pending(db_session, rep.user_id)
    assert [(item.name, item.company, item.kind) for item in mine.items] == [("Mike Stone", "Northwind Traders", "connected")]
    assert (await suggestions.pending(db_session, other)).items == []


async def test_two_prospects_with_one_address_are_not_guessed_the_reps_own_one_is_suggested(db_session):
    rep = await rep_actor(db_session)
    step, mine = await _dana(db_session, rep, address="https://www.linkedin.com/in/shared-slug")
    other = await make_user(db_session, role="ae", name="Someone Else", email=f"x.{uuid.uuid4().hex[:6]}@beacon.li")
    account = await make_account(db_session, name="Elsewhere", domain=f"e{uuid.uuid4().hex[:4]}.com", assigned_to_id=other)
    await make_prospect(db_session, account, first_name="Dana", last_name="Lee", linkedin_url="https://www.linkedin.com/in/shared-slug", assigned_to_id=other)

    done = await _sweep(db_session, rep, url="https://www.linkedin.com/in/shared-slug")

    assert done.matched == 0 and await _status(db_session, step.id) == "draft"
    assert [row[0] for row in await _rows(db_session, "SELECT contact_id FROM linkedin_suggestion")] == [mine.id]


async def test_answering_yes_saves_the_address_and_settles_the_connect_step(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items
    assert await _status(db_session, step.id) == "draft"

    await suggestions.answer(db_session, rep.user_id, item.id, "yes", WORKING)

    assert await _status(db_session, step.id) == "sent"
    assert await _rows(db_session, "SELECT address_key, kind, contact_id FROM linkedin_learned_address") == [("/in/dana-lee-123", "slug_change", contact.id)]
    assert (await suggestions.pending(db_session, rep.user_id)).items == []
    again = Matcher(db_session, rep.user_id)
    await again.prime(["https://www.linkedin.com/in/dana-lee-123"])
    assert await again.find("https://www.linkedin.com/in/dana-lee-123", None, None) == contact.id
    with pytest.raises(Unprocessable):
        await suggestions.answer(db_session, rep.user_id, item.id, "no", WORKING)


async def test_answering_no_stops_it_for_good_even_if_the_company_is_confirmed_later(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items

    await suggestions.answer(db_session, rep.user_id, item.id, "no", WORKING)
    done = await _sweep(db_session, rep, headline="VP at Acme Payroll")
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")

    assert done.matched == 0 and await _status(db_session, step.id) == "draft"
    assert await _rows(db_session, "SELECT status FROM linkedin_suggestion") == [("no",)] and (await suggestions.pending(db_session, rep.user_id)).items == []
    assert await _rows(db_session, "SELECT 1 FROM linkedin_learned_address") == []


async def test_a_rep_cannot_answer_another_reps_suggestion(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items

    with pytest.raises(NotFound):
        await suggestions.answer(db_session, other.user_id, item.id, "yes", WORKING)
    assert (await suggestions.pending(db_session, other.user_id)).items == [] and len((await suggestions.pending(db_session, rep.user_id)).items) == 1
    assert await _rows(db_session, "SELECT 1 FROM linkedin_learned_address") == []


async def test_a_conversation_by_member_id_is_a_message_suggestion_and_nothing_stored_but_the_address(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    conversation = MonitorConversation.model_validate({"person_url": MEMBER, "person_url_kind": "member_id", "name": "Dana Lee", "headline": "Somewhere else", "new_sent": ["hello"]})

    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[conversation]), WORKING)

    assert done.matched == 0
    assert await _rows(db_session, "SELECT contact_id, address_key, kind FROM linkedin_suggestion") == [(contact.id, "/in/acoaab1234567890abcdef", "message")]
