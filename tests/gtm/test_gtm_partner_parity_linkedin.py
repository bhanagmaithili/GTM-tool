"""Partner parity (bundle E3): Find their LinkedIn with Accept / Reject, and Is-this-them, run in Partnerships exactly as in Sales and
never touch a Sales person. Every search goes to a fake treg; nothing real is called."""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import suggestions, watching
from gtm.modules.linkedin_send.read_schemas import SweepBody, SweepInvite
from gtm.modules.outreach import address_finder, page
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.platform.errors import Forbidden
from tests.gtm.partner_parity import partner_rep, partner_side, sales_side
from tests.gtm.test_gtm_address_finder import DANA, GOOD, fake
from tests.gtm.test_gtm_linkedin_send import WORKING, connect_step, email_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import draft_of, rep_actor
from tests.gtm.test_gtm_research import billed

pytestmark = pytest.mark.usefixtures("verify_off")
WEB = {"serper.web.search": billed(1000, organic=[GOOD])}


async def _no_address(session, side, name: str = "Dana"):
    draft = await draft_of(session, side.contact)
    contact = await session.get(ProspectRecord, side.contact)
    contact.first_name, contact.last_name, contact.linkedin_url = name, "Lee", None
    draft.body, draft.generated_body, draft.opened_at = "Hi, let's connect.", "Hi, let's connect.", WORKING
    await session.execute(text("UPDATE companies SET name = 'Kyriba, Inc.' WHERE id = :id"), {"id": contact.company_id})
    await session.flush()
    return draft, contact


async def test_a_partner_rep_finds_accepts_and_the_address_is_saved_on_the_partner_person_only(db_session):
    rep = await partner_rep(db_session)
    side = await partner_side(db_session, rep, "Dana", steps=[connect_step(), email_step(1)])
    draft, contact = await _no_address(db_session, side)
    assert draft.workspace == "partner"
    sales = await sales_side(db_session, rep, "Sam", steps=[connect_step(), email_step(1)])  # a Sales person with no address in the same rep's hands
    sales_contact = await db_session.get(ProspectRecord, sales.contact)
    sales_contact.linkedin_url = None
    workspace.scope(db_session, workspace.PARTNER)

    seen: list[httpx.Request] = []
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake(seen, **WEB))
    assert (found.state, found.url, found.via) == ("found", DANA, "google") and len(seen) == 1
    card = await address_finder.answer(db_session, rep, draft.id, found.suggestion_id, True, WORKING)
    assert card.contact.linkedin_url == DANA + "/"
    await db_session.refresh(contact)
    assert contact.linkedin_url == DANA + "/"
    await db_session.refresh(sales_contact)
    assert sales_contact.linkedin_url is None  # nothing leaked to the Sales person


async def test_a_partner_reject_is_remembered_and_there_is_no_cap(db_session):
    rep = await partner_rep(db_session)
    seen: list[httpx.Request] = []
    web = fake(seen, **WEB)
    first = await partner_side(db_session, rep, "P0", steps=[connect_step(), email_step(1)])
    draft, contact = await _no_address(db_session, first)
    found = await address_finder.find(db_session, rep, draft.id, WORKING, web)
    await address_finder.answer(db_session, rep, draft.id, found.suggestion_id, False, WORKING)
    await db_session.refresh(contact)
    assert contact.linkedin_url is None
    assert (await address_finder.find(db_session, rep, draft.id, WORKING.replace(day=6), web)).state == "none"  # rejected page is not offered again
    for index in range(1, 28):  # past the old 25-a-rep cap
        side = await partner_side(db_session, rep, f"P{index}", steps=[connect_step(), email_step(1)])
        extra, _ = await _no_address(db_session, side)
        assert (await address_finder.find(db_session, rep, extra.id, WORKING, web)).state == "found"


async def test_only_the_partner_reps_own_card_can_be_searched_and_the_suggestion_rides_on_the_partner_review_page_only(db_session):
    rep, other = await partner_rep(db_session), await rep_actor(db_session)
    side = await partner_side(db_session, rep, "Dana", steps=[connect_step(), email_step(1)])
    draft, _ = await _no_address(db_session, side)
    with pytest.raises(Forbidden):
        await address_finder.find(db_session, other, draft.id, WORKING, fake([]))
    found = await address_finder.find(db_session, rep, draft.id, WORKING, fake([], **WEB))

    review = await page.build(db_session, rep, None, "UTC", WORKING)
    cards = {c.id: c for group in (review.due_today, review.overdue, review.upcoming, review.approved, review.needs_you) for c in group}
    assert cards[draft.id].address_hint.suggestion_id == found.suggestion_id
    workspace.scope(db_session, workspace.SALES)  # the same rep's Sales page does not list the partner card
    sales_review = await page.build(db_session, rep, None, "UTC", WORKING)
    assert draft.id not in {c.id for group in (sales_review.due_today, sales_review.overdue, sales_review.upcoming, sales_review.approved, sales_review.needs_you) for c in group}


async def test_is_this_them_is_asked_answered_and_saved_for_a_partner_person(db_session):
    rep = await partner_rep(db_session)
    side = await partner_side(db_session, rep, "Dana", steps=[connect_step(), email_step(1)])
    draft, contact = await _no_address(db_session, side)
    await db_session.execute(text("UPDATE companies SET name = 'Acme Payroll' WHERE id = :id"), {"id": contact.company_id})
    sweep = SweepInvite(linkedin_url="https://www.linkedin.com/in/dana-lee-123", person_name="Dana Lee", headline="VP at Elsewhere Ltd", sent_days_ago=1)
    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), invites=[sweep]), WORKING)
    assert (done.matched, done.dropped) == (0, 1)
    [item] = (await suggestions.pending(db_session, rep.user_id)).items
    assert (item.name, item.kind) == ("Dana Lee", "invite") and item.read.linkedin_url.endswith("/in/dana-lee-123")
    await suggestions.answer(db_session, rep.user_id, item.id, "yes", WORKING)
    assert (await suggestions.pending(db_session, rep.user_id)).items == []
    assert (await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)).status == "sent"
