"""Send all back to review (Rakesh, 5 Nov): a rep's LinkedIn steps waiting for Watchtower go back to drafts with their words kept, in one request."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import queue, settings as send_settings, verify
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.outreach import actions, send_back
from gtm.modules.outreach.models import OutreachDraftRecord
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, _item, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.asyncio


async def _draft(session, draft_id) -> OutreachDraftRecord:
    return await session.get(OutreachDraftRecord, draft_id, populate_existing=True)


async def _touches(session) -> int:
    return int(await session.scalar(text("SELECT count(*) FROM activities WHERE type = 'linkedin'")) or 0)


async def test_approved_and_checking_steps_go_back_to_drafts_with_their_words_and_nothing_is_sent_or_logged(db_session):
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    approved = await _approved(db_session, rep, "Dana", body="Hi Dana, let's connect.")
    marked = await _campaign_step(db_session, rep, "Omar", body="Hi Omar, let's connect.")
    await actions.mark_sent(db_session, rep, marked.id, WORKING)
    theirs = await _approved(db_session, other, "Eve")
    plain = await _campaign_step(db_session, rep, "Lee")  # still a draft: nothing to send back
    before = await _touches(db_session)

    done = await send_back.send_back_to_review(db_session, rep, WORKING)

    assert (done.returned, done.skipped) == (2, 0)
    for step, words in ((approved, "Hi Dana, let's connect."), (marked, "Hi Omar, let's connect.")):
        back = await _draft(db_session, step.id)
        assert (back.status, back.body, back.approved_at, back.send_note) == ("draft", words, None, None)
    assert (await _draft(db_session, theirs.id)).status == "approved" and (await _draft(db_session, plain.id)).status == "draft"  # someone else's, and a draft, untouched
    assert (await _item(db_session, approved.id)).status == "cancelled" and await _touches(db_session) == before  # no touch, nothing sent
    check = (await db_session.scalars(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == marked.id))).one()
    assert check.status == "returned"


async def test_an_old_check_cannot_confirm_a_step_that_was_sent_back(db_session):
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = (await db_session.scalars(select(verify.VerifyCheckRecord))).one()
    await send_back.send_back_to_review(db_session, rep, WORKING)

    taken = await verify.acknowledge(db_session, rep.user_id, verify.VerifyAck(results=[verify.VerifyResult(id=check.id, result="confirmed")]), WORKING)

    assert taken == 0 and (await _draft(db_session, draft.id)).status == "draft"  # refused, and nothing is logged
    assert await _touches(db_session) == 0
    assert (await verify.checks_for(db_session, rep.user_id, "watchtower/0.3.9", WORKING)).items == []  # and it isn't asked for again


async def test_a_step_watchtower_has_right_now_is_left_alone_and_approving_again_undoes_it(db_session):
    rep = await rep_actor(db_session)
    taken, waiting = await _approved(db_session, rep, "Dana"), await _approved(db_session, rep, "Omar")
    item = await _item(db_session, taken.id)
    item.status, item.picked_at = queue.PICKED, WORKING
    await db_session.flush()

    done = await send_back.send_back_to_review(db_session, rep, WORKING)

    assert (done.returned, done.skipped) == (1, 1)
    assert (await _draft(db_session, taken.id)).status == "approved" and (await _draft(db_session, waiting.id)).status == "draft"
    await actions.approve(db_session, rep, waiting.id, WORKING)  # undo = approve again
    assert (await _draft(db_session, waiting.id)).status == "approved"
    assert (await db_session.scalars(select(LinkedInSendItemRecord).where(LinkedInSendItemRecord.draft_id == waiting.id, LinkedInSendItemRecord.status == "approved"))).one()
