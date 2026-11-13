"""Find their LinkedIn on a LinkedIn step with no address (Rakesh, 14 Nov 2026): on click only, caps, Yes and No. Every search goes to a fake treg; nothing real is called."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text

from gtm.integrations import treg
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import address_finder
from gtm.modules.outreach.address_finder import REP_DAILY_CAP, WORKSPACE_DAILY_CAP
from gtm.modules.outreach.models import AddressSuggestionRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_research import billed, treg_api

DANA = "https://www.linkedin.com/in/dana-lee"
GOOD = {"title": "Dana Lee - VP Services - Kyriba | LinkedIn", "link": DANA + "/?trk=x", "snippet": ""}
EXA_GOOD = {"title": "Dana Lee - VP Services - Kyriba | LinkedIn", "url": DANA}
WRONG = {"title": "Dana Lee - Acme | LinkedIn", "link": "https://www.linkedin.com/in/dana-lee-9", "snippet": ""}


def fake(seen: list[httpx.Request], **routes: httpx.Response) -> treg.TregClient:
    return treg.TregClient("tok", transport=treg_api(seen, routes))


async def _prospect(session, rep, name: str = "Dana"):
    draft = await _campaign_step(session, rep, name)
    contact = await session.get(ProspectRecord, draft.contact_id)
    contact.linkedin_url, contact.first_name, contact.last_name = None, "Dana", "Lee"
    (await session.get(AccountRecord, contact.company_id)).name = "Kyriba, Inc."
    await session.flush()
    return draft, contact


async def _rows(session) -> list[AddressSuggestionRecord]:
    return list((await session.scalars(select(AddressSuggestionRecord))).all())


async def _spent(session) -> list[tuple[str, str]]:
    return [tuple(row) for row in (await session.execute(text("SELECT model, feature FROM ai_calls WHERE feature = 'draft_profile' ORDER BY id"))).all()]


async def test_google_s_good_result_is_suggested_and_the_call_is_logged(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **{"serper.web.search": billed(1000, organic=[WRONG, GOOD])}))
    assert (found.state, found.url, found.via, found.name, found.company) == ("found", DANA, "google", "Dana Lee", "Kyriba, Inc.")
    assert [r.url.path for r in seen] == ["/call/serper.web.search"]  # Exa was not asked.
    assert await _spent(db_session) == [("treg:serper.web.search", "draft_profile")]


async def test_exa_is_asked_when_google_gave_nothing_sure(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    routes = {"serper.web.search": billed(1000, organic=[WRONG]), "exa.web.search": billed(7000, results=[EXA_GOOD])}
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **routes))
    assert (found.state, found.url, found.via) == ("found", DANA, "exa")
    assert len(await _spent(db_session)) == 2


async def test_exa_failing_leaves_google_s_answer_alone(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake([], **{"serper.web.search": billed(1000, organic=[WRONG]), "exa.web.search": httpx.Response(500, json={})}))
    assert found.state == "none" and found.url is None  # Nothing sure, and no error for the rep.
    [row] = await _rows(db_session)
    assert (row.via, row.status) == ("none", "none")


async def test_nothing_sure_says_so_and_pressing_again_is_not_billed(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[WRONG]), "exa.web.search": billed(7000, results=[])})
    first = await address_finder.find(db_session, rep, draft.id, WORKING, web)
    assert first.state == "none" and "aste the address" in (first.message or "")
    count = len(seen)
    again = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(hours=1), web)
    assert again.state == "none" and len(seen) == count and len(await _rows(db_session)) == 1
    await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(days=1, hours=1), web)  # A day on it may look again.
    assert len(seen) > count


async def test_a_repeated_click_on_a_found_profile_shows_the_same_card_and_bills_nothing(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    first = await address_finder.find(db_session, rep, draft.id, WORKING, web)
    second = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(minutes=5), web)
    assert second.suggestion_id == first.suggestion_id and second.url == DANA
    assert len(seen) == 1 and len(await _spent(db_session)) == 1


async def test_without_treg_it_says_so_and_asks_for_the_address(db_session, monkeypatch):
    from gtm.modules.research import web as research_web

    monkeypatch.setattr(research_web, "client", lambda tags: None)
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    found = await address_finder.find(db_session, rep, draft.id, WORKING)
    assert found.state == "unavailable" and "paste the address" in (found.message or "")
    assert await _rows(db_session) == [] and await _spent(db_session) == []


async def test_a_search_that_nobody_answered_keeps_nothing_so_it_can_be_tried_again(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake([]))  # every route answers 404
    assert found.state == "unavailable" and await _rows(db_session) == []


async def _used_up(session, count: int, by: uuid.UUID, on: uuid.UUID, at: datetime) -> None:
    for _ in range(count):
        session.add(AddressSuggestionRecord(id=uuid.uuid4(), contact_id=on, requested_by=by, url=None, via="none", status="none", created_at=at))
    await session.flush()


LIMIT = "Daily limit reached, paste the address instead."


async def test_a_rep_over_their_day_s_cap_is_told_to_paste_and_nothing_is_searched(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    other, _ = await _prospect(db_session, rep, "Other")
    await _used_up(db_session, REP_DAILY_CAP, rep.user_id, other.contact_id, WORKING - timedelta(hours=3))
    seen: list[httpx.Request] = []
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])}))
    assert (found.state, found.message) == ("limit", LIMIT) and seen == []
    # Yesterday's finds are not today's.
    again = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(hours=22), fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])}))
    assert again.state == "found" and len(seen) == 1


async def test_the_workspace_cap_stops_everyone_even_a_rep_with_room(db_session):
    rep, other_rep = await rep_actor(db_session), await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    elsewhere, _ = await _prospect(db_session, other_rep, "Else")
    await _used_up(db_session, WORKSPACE_DAILY_CAP, other_rep.user_id, elsewhere.contact_id, WORKING - timedelta(hours=1))
    seen: list[httpx.Request] = []
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])}))
    assert (found.state, found.message) == ("limit", LIMIT) and seen == []


async def test_yes_saves_the_address_and_the_card_is_gone(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake([], **{"serper.web.search": billed(1000, organic=[GOOD])}))
    card = await address_finder.answer(db_session, rep, draft.id, found.suggestion_id, True, WORKING)
    assert card.contact.linkedin_url == DANA + "/"
    await db_session.refresh(contact)
    assert contact.linkedin_url == DANA + "/"
    [row] = await _rows(db_session)
    assert row.status == "yes"
    assert (await address_finder.find(db_session, rep, draft.id, WORKING, fake([]))).state == "has_address"  # Nothing more to find.


async def test_no_is_remembered_for_that_person_and_that_page(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    web = fake([], **{"serper.web.search": billed(1000, organic=[GOOD])})
    found = await address_finder.find(db_session, rep, draft.id, WORKING, web)
    await address_finder.answer(db_session, rep, draft.id, found.suggestion_id, False, WORKING)
    await db_session.refresh(contact)
    assert contact.linkedin_url is None
    # A day on, the search finds the same page: it is not offered again.
    later = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(days=2), web)
    assert later.state == "none" and later.url is None


async def test_an_address_they_gained_meanwhile_is_never_replaced(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake([], **{"serper.web.search": billed(1000, organic=[GOOD])}))
    contact.linkedin_url = "https://www.linkedin.com/in/someone-else/"
    await db_session.flush()
    card = await address_finder.answer(db_session, rep, draft.id, found.suggestion_id, True, WORKING)
    assert card.contact.linkedin_url == "https://www.linkedin.com/in/someone-else/"
    assert (await _rows(db_session))[0].status == "kept"
    # And the finder does not search for someone who has one.
    seen: list[httpx.Request] = []
    assert (await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(days=3), fake(seen))).state == "has_address" and seen == []


async def test_only_whoever_sends_it_or_an_admin_can_find_and_an_email_step_has_no_use_for_it(db_session):
    from gtm.modules.outreach.models import OutreachDraftRecord

    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    with pytest.raises(Forbidden):
        await address_finder.find(db_session, other, draft.id, WORKING, fake([]))
    (await db_session.get(OutreachDraftRecord, draft.id)).channel = "email"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="LinkedIn step"):
        await address_finder.find(db_session, rep, draft.id, WORKING, fake([]))
