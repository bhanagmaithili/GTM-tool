"""An open "Is this them?" suggestion keeps what the read showed, both sides are returned, and the text is cleared when the rep answers (13 Nov 2026)."""
from __future__ import annotations

import pytest

from gtm.modules.linkedin_send import names, suggestions, watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation
from tests.gtm.test_gtm_linkedin_send import WORKING, reachable  # noqa: F401
from tests.gtm.test_gtm_linkedin_suggestions import _dana, _rows, _sweep
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
MEMBER = "https://www.linkedin.com/in/ACoAAB1234567890abcdef"
READ = "SELECT read_name, read_headline, read_company FROM linkedin_suggestion"


async def test_the_company_is_the_part_of_the_headline_after_at_or_an_at_sign():
    assert names.company_of_headline("VP Services at Acme Payroll") == "Acme Payroll"
    assert names.company_of_headline("Sales @ Acme") == "Acme"
    assert names.company_of_headline("Sales @Acme") == "Acme"
    assert names.company_of_headline("Founder and CEO") is None
    assert names.company_of_headline(None) is None


async def test_pending_returns_both_sides_and_the_read_text_is_stored(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")

    assert await _rows(db_session, READ) == [("Dana Lee", "VP at Elsewhere Ltd", "Elsewhere Ltd")]
    [item] = (await suggestions.pending(db_session, rep.user_id)).items
    assert (item.read.name, item.read.headline, item.read.company) == ("Dana Lee", "VP at Elsewhere Ltd", "Elsewhere Ltd")
    assert item.read.linkedin_url == "https://www.linkedin.com/in/dana-lee-123"
    assert item.read.kind_label == "seen as a pending invitation" and item.read.seen_on is not None
    assert item.crm.id == contact.id and item.crm.crm_path == f"/prospects/{contact.id}" and item.crm.name == "Dana Lee"
    assert item.crm.company == "Acme Payroll" and item.crm.linkedin_url == contact.linkedin_url
    assert item.why.name_matches is True and item.why.company_matches is False
    assert (item.name, item.company, item.kind) == ("Dana Lee", "Acme Payroll", "invite")  # the older fields are kept


async def test_the_why_line_sees_the_crm_company_in_the_headline(db_session):
    rep = await rep_actor(db_session)
    _, contact = await _dana(db_session, rep)
    await suggestions.suggest(db_session, rep.user_id, contact.id, "/in/x", "connected", None, WORKING, read_name="Dana Lee", read_headline="VP Services at ACME payroll, advisor")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items
    assert item.why.company_matches is True and item.read.kind_label == "seen as a connection"


async def test_a_member_id_gives_no_linkedin_link(db_session):
    rep = await rep_actor(db_session)
    await _dana(db_session, rep)
    await _sweep(db_session, rep, url=MEMBER, name="Dana Lee", headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items
    assert item.read.linkedin_url is None
    assert suggestions.public_profile_url("/sales/lead/abc") is None
    assert suggestions.public_profile_url("/in/dana-lee") == "https://www.linkedin.com/in/dana-lee"


async def test_the_read_text_is_cut_to_200_and_a_refresh_keeps_it(db_session):
    rep = await rep_actor(db_session)
    _, contact = await _dana(db_session, rep)
    now = WORKING
    await suggestions.suggest(db_session, rep.user_id, contact.id, "/in/x", "invite", None, now, read_name="  " + "n" * 300, read_headline="h" * 300)
    await suggestions.suggest(db_session, rep.user_id, contact.id, "/in/x", "invite", None, now)  # a read with nothing to say changes nothing
    [(name, headline, company)] = await _rows(db_session, READ)
    assert len(name) == 200 and len(headline) == 200 and company is None


async def test_yes_clears_the_read_text_and_still_learns_the_address(db_session):
    rep = await rep_actor(db_session)
    step, contact = await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items

    await suggestions.answer(db_session, rep.user_id, item.id, "yes", WORKING)

    assert await _rows(db_session, READ) == [(None, None, None)]
    assert await _rows(db_session, "SELECT address_key, contact_id FROM linkedin_learned_address") == [("/in/dana-lee-123", contact.id)]
    assert (await suggestions.pending(db_session, rep.user_id)).items == []


async def test_no_clears_the_read_text(db_session):
    rep = await rep_actor(db_session)
    await _dana(db_session, rep)
    await _sweep(db_session, rep, headline="VP at Elsewhere Ltd")
    [item] = (await suggestions.pending(db_session, rep.user_id)).items

    await suggestions.answer(db_session, rep.user_id, item.id, "no", WORKING)

    assert await _rows(db_session, "SELECT status, read_name, read_headline, read_company FROM linkedin_suggestion") == [("no", None, None, None)]


async def test_a_message_read_by_name_keeps_the_name_and_headline(db_session):
    rep = await rep_actor(db_session)
    await _dana(db_session, rep)
    await _dana(db_session, rep)  # two people with the name: never settled, each a suggestion
    body = MonitorBody(conversations=[MonitorConversation(person_name="Dana Lee", person_url=MEMBER, person_url_kind="member_id", headline="VP at Acme Payroll", observed_at=WORKING.isoformat())])
    await watching.monitor(db_session, rep.user_id, body, WORKING)
    rows = await _rows(db_session, READ)
    assert rows and all(row == ("Dana Lee", "VP at Acme Payroll", "Acme Payroll") for row in rows)
