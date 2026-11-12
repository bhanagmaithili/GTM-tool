"""A connect the rep sent by hand from a profile page, with no step open for it, still counts: the observed report logs a touch on its day, once (13 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import watching
from gtm.modules.linkedin_send.read_schemas import ObservedBody, ObservedEvent
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _contact

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]


async def test_an_observed_connect_with_no_open_step_logs_one_touch_and_a_repeat_adds_none(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    draft.status = "discarded"  # no step is open for this person
    await db_session.flush()
    now = utc_now_naive() + timedelta(hours=1)
    event = ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url, observed_at=now.isoformat())
    for _ in range(2):
        await watching.observed(db_session, rep.user_id, ObservedBody(events=[event]), now)
    count = (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact.id})).scalar()
    assert count == 1
