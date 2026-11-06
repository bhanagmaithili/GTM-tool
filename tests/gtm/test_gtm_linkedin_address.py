"""Adding the LinkedIn address on the card of someone whose LinkedIn step has none (Rakesh, 6 Nov 2026)."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.outreach import linkedin_address, page
from gtm.modules.prospects.linkedin_address import public_profile
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step
from tests.gtm.test_gtm_outreach import admin_actor, rep_actor

DANA = "https://www.linkedin.com/in/dana-lee/"


@pytest.mark.parametrize(
    "raw",
    [
        "https://www.linkedin.com/in/dana-lee/", "linkedin.com/in/dana-lee", "http://linkedin.com/in/Dana-Lee?utm_source=share&trk=x", "https://uk.linkedin.com/in/dana-lee/details/experience/",
        "  www.linkedin.com/in/dana-lee#top  ",
    ],
)
def test_a_public_profile_is_stored_the_same_way_whatever_was_pasted(raw):
    assert public_profile(raw) == DANA


@pytest.mark.parametrize(
    ("raw", "words"),
    [
        ("https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH", "Sales Navigator"),
        ("https://www.linkedin.com/company/acme/", "company page"),
        ("https://www.linkedin.com/search/results/people/?keywords=dana", "search"),
        ("https://www.linkedin.com/messaging/thread/2-abc/", "messaging"),
        ("https://www.linkedin.com/in/ACoAABvTzmQBw2jrLhQp9X7aYtv0l1NfH5d3sQE", "internal id"),
        ("https://www.linkedin.com/in/", "isn't a person"),
        ("https://example.com/in/dana-lee", "isn't a LinkedIn address"),
        ("not a link", "isn't a LinkedIn address"),
        ("", "Paste their LinkedIn address"),
    ],
)
def test_anything_but_a_persons_public_profile_is_refused_in_plain_words(raw, words):
    with pytest.raises(Unprocessable, match=words):
        public_profile(raw)


async def _without_address(session, rep):
    draft = await _campaign_step(session, rep)
    contact = await session.get(ProspectRecord, draft.contact_id)
    contact.linkedin_url = None
    await session.flush()
    return draft, contact


async def test_the_rep_who_sends_it_saves_the_address_and_the_card_can_open_it(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _without_address(db_session, rep)
    card = await linkedin_address.save(db_session, rep, draft.id, "linkedin.com/in/Dana-Lee?trk=share", WORKING)
    assert card.contact.linkedin_url == DANA
    await db_session.refresh(contact)
    assert contact.linkedin_url == DANA
    # The same history a rep's edit leaves, and a small activity on the timeline.
    assert (await db_session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'field_change'"), {"id": contact.id})).scalar() == f"LinkedIn address added by {rep.name}: {DANA}"
    edits = (await db_session.execute(text("SELECT count(*) FROM audit_log WHERE table_name = 'contacts' AND row_id = :id AND actor_id = :actor AND changes->'linkedin_url'->>'to' = :to"), {"id": contact.id, "actor": rep.user_id, "to": DANA})).scalar()
    assert edits == 1
    shown = await page.build(db_session, rep, None, "UTC", WORKING)
    assert DANA in shown.model_dump_json()


async def test_saving_the_same_address_again_changes_nothing(db_session):
    rep = await rep_actor(db_session)
    draft, contact = await _without_address(db_session, rep)
    await linkedin_address.save(db_session, rep, draft.id, DANA, WORKING)
    await linkedin_address.save(db_session, rep, draft.id, DANA, WORKING)
    count = (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :id AND content LIKE 'LinkedIn address added%'"), {"id": contact.id})).scalar()
    assert count == 1


async def test_an_admin_can_but_another_rep_cant_and_a_bad_address_changes_nothing(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft, contact = await _without_address(db_session, rep)
    with pytest.raises(Forbidden):
        await linkedin_address.save(db_session, other, draft.id, DANA, WORKING)
    with pytest.raises(Unprocessable, match="Sales Navigator"):
        await linkedin_address.save(db_session, rep, draft.id, "https://www.linkedin.com/sales/lead/ACwAAB123", WORKING)
    await db_session.refresh(contact)
    assert contact.linkedin_url is None
    await linkedin_address.save(db_session, await admin_actor(db_session), draft.id, DANA, WORKING)
    await db_session.refresh(contact)
    assert contact.linkedin_url == DANA


async def test_an_email_step_has_no_use_for_a_linkedin_address(db_session):
    from gtm.modules.outreach.models import OutreachDraftRecord

    rep = await rep_actor(db_session)
    draft, _ = await _without_address(db_session, rep)
    (await db_session.get(OutreachDraftRecord, draft.id)).channel = "email"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="LinkedIn step"):
        await linkedin_address.save(db_session, rep, draft.id, DANA, WORKING)
