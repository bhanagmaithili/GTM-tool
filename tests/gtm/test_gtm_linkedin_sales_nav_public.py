"""A Sales Navigator lead address seen with the person's public address is learned, so the lead address matches afterwards (13 Nov)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import suggestions, watching
from gtm.modules.linkedin_send.read_schemas import ObservedBody, ObservedEvent
from gtm.modules.watchtower.matching import person_key
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _contact

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]

LEAD = "https://www.linkedin.com/sales/lead/ACwAAB123xyz,NAME_SEARCH,abcd"


async def _touches(session, contact_id) -> int:
    return (await session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact_id})).scalar()


async def test_a_lead_address_with_a_public_address_is_learned_and_a_later_read_by_the_lead_alone_matches(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    draft.status = "discarded"
    await db_session.flush()
    now = utc_now_naive() + timedelta(hours=1)
    first = ObservedEvent(kind="connect_pending", linkedin_url=LEAD, public_url=contact.linkedin_url, observed_at=now.isoformat())
    await watching.observed(db_session, rep.user_id, ObservedBody(events=[first]), now)
    key = person_key(LEAD)
    assert await suggestions.learned_for(db_session, rep.user_id, {key}) == {key: contact.id}
    assert await _touches(db_session, contact.id) == 1

    later = now + timedelta(days=1)
    result = await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=LEAD, observed_at=later.isoformat())]), later)
    assert result.ignored == 0
    assert await _touches(db_session, contact.id) == 1  # the same day's touch is not doubled, and the lead matched (not ignored)


async def test_a_lead_with_a_public_address_nobody_has_learns_nothing_and_never_raises(db_session):
    rep = await rep_actor(db_session)
    now = utc_now_naive()
    event = ObservedEvent(kind="connect_pending", linkedin_url=LEAD, public_url="https://www.linkedin.com/in/nobody-at-all", observed_at=now.isoformat())
    result = await watching.observed(db_session, rep.user_id, ObservedBody(events=[event]), now)
    assert result.received == 1 and result.ignored == 1
    assert await suggestions.learned_for(db_session, rep.user_id, {person_key(LEAD)}) == {}
