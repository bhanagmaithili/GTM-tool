"""The honest Watchtower tag on a LinkedIn step (12 Nov): confirmed, waiting, done on the rep's word, or marked sent by the rep."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import event

from gtm.modules.linkedin_send import tags, verify
from gtm.modules.outreach import actions
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, reachable  # noqa: F401
from gtm.modules.linkedin_send import settings as send_settings
from tests.gtm.test_gtm_linkedin_verify_mark_sent import _ack, _check, _fresh, _on
from tests.gtm.test_gtm_outreach import rep_actor


async def _off(session) -> None:
    row = await send_settings.row_of(session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": False}
    await session.flush()


async def _tag(session, draft_id):
    return (await tags.for_drafts(session, [await _fresh(session, draft_id)])).get(draft_id)


async def test_confirmed_by_watchtower_says_so_with_the_time(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    await _ack(db_session, rep, await _check(db_session, draft.id), "confirmed", seen_at=WORKING - timedelta(hours=2))
    tag = await _tag(db_session, draft.id)
    assert tag.state == "confirmed" and tag.at is not None


async def test_waiting_after_the_click_and_while_checking(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    opened = await _approved(db_session, rep, "Ana")
    assert await _tag(db_session, opened.id) is None  # not opened yet: no tag
    opened.linkedin_clicked_at = WORKING
    await db_session.flush()
    assert (await _tag(db_session, opened.id)).state == "waiting"
    checking = await _campaign_step(db_session, rep, "Bo")
    await actions.mark_sent(db_session, rep, checking.id, WORKING)
    assert (await _fresh(db_session, checking.id)).status == verify.CHECKING
    assert (await _tag(db_session, checking.id)).state == "waiting"


async def test_expiry_and_the_12_nov_settle_are_done_on_the_reps_word(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    expired = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, expired.id, WORKING)
    assert await verify.expire(db_session, WORKING + timedelta(hours=48)) == 1
    tag = await _tag(db_session, expired.id)
    assert tag.state == "rep_word" and "48 hours" in tag.why
    settled = await _campaign_step(db_session, rep, "Cy")
    await actions.mark_sent(db_session, rep, settled.id, WORKING)
    await verify.settle_by_word(db_session, await _fresh(db_session, settled.id), rep.user_id, WORKING, WORKING, "Marked done on the rep's word (2026-11-12)", check=await _check(db_session, settled.id))
    tag = await _tag(db_session, settled.id)
    assert tag.state == "rep_word" and "12 Nov" in tag.why


async def test_plain_mark_sent_with_the_check_off_is_marked_by_the_rep(db_session):
    await _off(db_session)
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert (await _fresh(db_session, draft.id)).status == "sent"
    assert (await _tag(db_session, draft.id)).state == "rep_marked"


async def test_a_sent_step_with_no_touch_is_marked_by_the_rep_and_other_channels_have_none(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    draft.status, draft.sent_at = "sent", WORKING
    await db_session.flush()
    assert (await _tag(db_session, draft.id)).state == "rep_marked"
    draft.channel = "email"
    assert await _tag(db_session, draft.id) is None


async def test_a_page_of_cards_costs_one_query(db_session):
    await _off(db_session)
    rep = await rep_actor(db_session)
    drafts = []
    for name in ("Ana", "Bo", "Cy"):
        draft = await _approved(db_session, rep, name)
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
        drafts.append(await _fresh(db_session, draft.id))
    seen: list[str] = []
    engine = db_session.get_bind().sync_engine if hasattr(db_session.get_bind(), "sync_engine") else db_session.get_bind()
    listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        found = await tags.for_drafts(db_session, drafts)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len(found) == 3 and len(seen) == 1
    assert {tag.state for tag in found.values()} == {"rep_marked"}


async def test_the_card_and_the_delivery_items_carry_the_tag(db_session):
    from gtm.modules.outreach import deliveries, page

    await _off(db_session)
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    card = await page.card_of(db_session, draft.id)
    assert card.watchtower_tag is not None and card.watchtower_tag.state == "rep_marked"
    steps = await deliveries.for_contact(db_session, draft.contact_id)
    assert [step.watchtower_tag.state for step in steps.steps] == ["rep_marked"]
