"""Before a LinkedIn step says "No LinkedIn address" or spends a search, look for a page the CRM already holds (Rakesh, 15 Nov 2026).

The rule is linkedin_watch/profile_finder._known: another prospect at the same account with the same name and a public linkedin.com/in/ page. Nothing is saved without a rep's say,
a person's own address is never replaced, and another account's person never leaks in.
"""
from __future__ import annotations

import httpx

from gtm.modules.outreach import address_finder, address_hints, known_address, linkedin_address
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import make_account, make_prospect
from tests.gtm.test_gtm_address_finder import GOOD, _prospect, _rows, _spent, fake
from tests.gtm.test_gtm_linkedin_send import WORKING
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_research import billed

TWIN = "https://www.linkedin.com/in/dana-lee-twin"


async def _twin(session, contact, url=TWIN, **names):
    """Another record of the same person at the same account, like the one on a deal."""
    return await make_prospect(session, contact.company_id, first_name=names.get("first", "Dana"), last_name=names.get("last", "Lee"), linkedin_url=url)


async def test_a_twin_at_the_account_is_offered_with_no_search_and_nothing_saved(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    await _twin(db_session, contact)
    seen: list[httpx.Request] = []
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])}))
    assert (found.state, found.url, found.via, found.suggestion_id) == ("found", TWIN, "crm", None)
    assert seen == [] and await _spent(db_session) == [] and await _rows(db_session) == []  # nothing searched, billed or stored
    await db_session.refresh(contact)
    assert contact.linkedin_url is None
    assert (await address_hints.hints_for(db_session, [contact.id]))[contact.id].known_url == TWIN


async def test_only_a_public_page_at_the_same_account_with_the_same_name_counts(db_session):
    rep = await rep_actor(db_session)
    _, contact = await _prospect(db_session, rep)
    other_account = await make_account(db_session, name="Elsewhere")
    await make_prospect(db_session, other_account, first_name="Dana", last_name="Lee", linkedin_url=TWIN)  # same name, another account: no leak
    await _twin(db_session, contact, "https://www.linkedin.com/sales/lead/ACwAAA123")  # Sales Navigator: not a public page
    await _twin(db_session, contact, "https://www.linkedin.com/in/ACoAAB999")  # a member id: not a public page
    await _twin(db_session, contact, TWIN, first="Dan")  # another person
    assert await known_address.for_contacts(db_session, [contact.id]) == {}
    assert await address_hints.hints_for(db_session, [contact.id]) == {}


async def test_a_person_with_their_own_address_is_never_touched_and_a_twin_with_none_gives_nothing(db_session):
    rep = await rep_actor(db_session)
    _, contact = await _prospect(db_session, rep)
    await _twin(db_session, contact)
    mine = await make_prospect(db_session, contact.company_id, first_name="Dana", last_name="Lee", linkedin_url="https://www.linkedin.com/in/dana-own")
    assert mine not in await known_address.for_contacts(db_session, [mine])
    bare = await make_account(db_session, name="Bare Co")
    lonely = await make_prospect(db_session, bare, first_name="Sam", last_name="Roe")
    await make_prospect(db_session, bare, first_name="Sam", last_name="Roe")
    assert await known_address.for_contacts(db_session, [lonely]) == {}


async def test_could_not_find_them_wins_and_use_it_saves_only_while_there_is_no_address(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    await _twin(db_session, contact)
    await linkedin_address.save(db_session, rep, draft.id, TWIN, WORKING)  # what Use it does: the same save as a pasted address
    saved = await db_session.get(ProspectRecord, contact.id)
    assert saved.linkedin_url and "dana-lee-twin" in saved.linkedin_url
    assert await known_address.for_contacts(db_session, [contact.id]) == {}  # now they have their own, so no more offer
    draft2, contact2 = await _prospect(db_session, rep, "Second")
    await _twin(db_session, contact2)
    await address_finder.not_found(db_session, rep, draft2.id, WORKING)
    assert (await address_hints.hints_for(db_session, [contact2.id]))[contact2.id].not_found is True
    assert (await address_finder.find(db_session, rep, draft2.id, WORKING, fake([]))).state == "nofind"
