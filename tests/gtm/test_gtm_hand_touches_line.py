"""The My Day line "N touches waiting on Review & send" (14 Nov 2026): the WhatsApp, iMessage and Video pitch drafts due today or earlier that make no My Day task."""
from __future__ import annotations

import pytest

from gtm.modules.outreach import page
from tests.gtm.test_gtm_hand_touch_steps import scene, touch
from tests.gtm.test_gtm_outreach import email_step, rep_actor, soon

pytestmark = pytest.mark.asyncio


async def test_the_line_counts_the_reps_own_hand_touches_due_by_today_and_nothing_else(db_session):
    rep, _contact, _enrollment = await scene(db_session, [touch("whatsapp"), touch("imessage").model_copy(update={"wait_amount": 2}), email_step(4)])
    other = await rep_actor(db_session)
    assert await page.hand_touches_for(db_session, rep, None, soon()) == 1  # the WhatsApp one; the iMessage is days away, the email isn't a hand touch
    assert await page.hand_touches_for(db_session, other, None, soon()) == 0  # not theirs
    assert await page.count_for(db_session, rep, None, soon()) >= 1  # the sidebar number still counts it


async def test_an_email_only_campaign_has_no_line(db_session):
    rep, _contact, _enrollment = await scene(db_session, [email_step(0)])
    assert await page.hand_touches_for(db_session, rep, None, soon()) == 0
