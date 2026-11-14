"""Find their LinkedIn on a LinkedIn step with no address (Rakesh, 14 Nov 2026): on click only, Yes and No, no daily cap. Every search goes to a fake treg; nothing real is called."""
from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, text

from gtm.integrations import treg
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import address_finder
from gtm.modules.outreach import address_hints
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


async def test_there_is_no_daily_cap_on_finds(db_session):
    rep = await rep_actor(db_session)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    for index in range(30):  # one more than the old 25-a-rep cap, then more
        draft, _ = await _prospect(db_session, rep, f"P{index}")
        found = await address_finder.find(db_session, rep, draft.id, WORKING, web)
        assert found.state == "found"
    assert len(seen) == 30


async def test_a_kept_suggestion_is_shown_again_after_a_day_and_never_searched_again(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    first = await address_finder.find(db_session, rep, draft.id, WORKING, web)
    later = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(days=3), web)
    assert later.state == "found" and later.suggestion_id == first.suggestion_id and len(seen) == 1


async def test_could_not_find_them_is_remembered_no_search_and_the_hint_says_so(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    await address_finder.not_found(db_session, rep, draft.id, WORKING)
    found = await address_finder.find(db_session, rep, draft.id, WORKING + timedelta(days=3), web)
    assert found.state == "nofind" and seen == []
    hint = (await address_hints.hints_for(db_session, [contact.id]))[contact.id]
    assert hint.not_found is True and hint.url is None


async def test_one_hint_query_serves_a_page_and_shows_only_what_is_waiting(db_session):
    rep = await rep_actor(db_session)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    waiting, other = await _prospect(db_session, rep, "A"), await _prospect(db_session, rep, "B")
    found = await address_finder.find(db_session, rep, waiting[0].id, WORKING, web)
    hints = await address_hints.hints_for(db_session, [waiting[1].id, other[1].id])
    assert list(hints) == [waiting[1].id] and hints[waiting[1].id].suggestion_id == found.suggestion_id and hints[waiting[1].id].url == DANA
    await address_finder.answer(db_session, rep, waiting[0].id, found.suggestion_id, False, WORKING)
    assert await address_hints.hints_for(db_session, [waiting[1].id]) == {}  # answered No: no longer asked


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


async def test_review_and_send_carries_the_kept_suggestion_on_every_card_with_one_lookup(db_session, monkeypatch):
    from gtm.modules.outreach import page

    rep = await rep_actor(db_session)
    seen: list[httpx.Request] = []
    web = fake(seen, **{"serper.web.search": billed(1000, organic=[GOOD])})
    drafts = [(await _prospect(db_session, rep, f"Q{i}"))[0] for i in range(3)]
    found = await address_finder.find(db_session, rep, drafts[0].id, WORKING, web)
    await address_finder.not_found(db_session, rep, drafts[1].id, WORKING)
    calls: list[int] = []
    real = address_hints.hints_for

    async def counted(session, contacts):
        calls.append(len(contacts))
        return await real(session, contacts)

    monkeypatch.setattr(address_hints, "hints_for", counted)
    review = await page.build(db_session, rep, None, "UTC", WORKING)
    cards = {card.id: card for group in (review.due_today, review.overdue, review.upcoming, review.approved, review.needs_you) for card in group}
    assert len(calls) == 1 and calls[0] >= 3  # one lookup for the whole page, however many cards
    assert cards[drafts[0].id].address_hint.suggestion_id == found.suggestion_id and cards[drafts[0].id].address_hint.url == DANA
    assert cards[drafts[1].id].address_hint.not_found is True
    assert cards[drafts[2].id].address_hint is None


async def test_an_admin_viewing_as_the_rep_can_find_and_it_is_booked_and_logged_against_the_admin(db_session):
    """Rakesh, 14 Nov: the Find press changes no campaign or prospect, so it works while viewing as. Accept, Reject and Could not find them stay the rep's."""
    from gtm.platform.auth import Actor
    from tests.gtm.factories import make_user

    rep = await rep_actor(db_session)
    draft, contact = await _prospect(db_session, rep)
    admin = await make_user(db_session, role="admin", name="Ann Admin")
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=admin)
    found = await address_finder.find(db_session, viewing, draft.id, WORKING, fake([], **{"serper.web.search": billed(1000, organic=[GOOD])}))
    assert (found.state, found.url) == ("found", DANA)
    (kept,) = await _rows(db_session)
    assert kept.requested_by == admin and kept.status == "open"
    assert [row[0] for row in (await db_session.execute(text("SELECT user_id FROM ai_calls WHERE feature = 'draft_profile'"))).all()] == [admin]
    logged = (await db_session.execute(text("SELECT summary, actor_id, impersonated_by FROM access_events WHERE action = 'find_linkedin'"))).one()
    assert logged[0] == f"Found LinkedIn for Dana Lee while viewing as {rep.name}" and (logged[1], logged[2]) == (rep.user_id, admin)
    await db_session.refresh(contact)
    assert contact.linkedin_url is None  # nothing on the prospect changed
    with pytest.raises(Forbidden):
        await address_finder.answer(db_session, viewing, draft.id, kept.id, True, WORKING)
    with pytest.raises(Forbidden):
        await address_finder.not_found(db_session, viewing, draft.id, WORKING)
