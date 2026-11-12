"""The closed loop between the CRM page and Watchtower (12 Nov 2026): the expectation ledger, its endpoints' work, the expiry, and the card's ledger."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.linkedin_send import loop, loop_view, watching
from gtm.modules.linkedin_send.loop_schemas import ExpectationAcked, ExpectationSeen
from gtm.modules.linkedin_send.models_loop import LinkedInExpectationRecord as _E
from gtm.modules.outreach import actions, tick
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_linkedin_verify_mark_sent import _check, _fresh, _on
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.asyncio
NOW = WORKING
SEEN = ExpectationSeen(observed_at=(WORKING - timedelta(minutes=20)).isoformat(), source="profile_flip")


async def _row(session, expectation_id) -> _E:
    return await session.get(_E, expectation_id, populate_existing=True)


async def _step(session, rep, name="Dana", kind="connect"):
    draft = await _approved(session, rep, name)
    if kind == "message":
        draft.channel = "linkedin_message"
        await session.flush()
    return draft


async def test_create_is_idempotent_and_canonicalises_an_in_address(db_session):
    rep = await rep_actor(db_session)
    draft = await _step(db_session, rep)
    contact = await db_session.get(ProspectRecord, draft.contact_id)
    contact.linkedin_url = "https://www.linkedin.com/in/Dana-Lee-123/?utm=x"
    await db_session.flush()
    first = await loop.create(db_session, rep.user_id, draft.id, NOW)
    again = await loop.create(db_session, rep.user_id, draft.id, NOW + timedelta(minutes=5))
    assert again.id == first.id and first.address == "/in/dana-lee-123" and first.kind == "connect" and first.status == "sent"
    assert first.expires_at - first.created_at == timedelta(hours=24)
    assert len((await db_session.scalars(select(_E))).all()) == 1


async def test_a_sales_navigator_address_and_a_message_step(db_session):
    rep = await rep_actor(db_session)
    draft = await _step(db_session, rep, kind="message")
    contact = await db_session.get(ProspectRecord, draft.contact_id)
    contact.linkedin_url = "https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH,x"
    await db_session.flush()
    made = await loop.create(db_session, rep.user_id, draft.id, NOW)
    assert made.address == "/sales/lead/ACwAAB123" and made.kind == "message"
    assert made.expires_at - made.created_at == timedelta(hours=72)


async def test_no_address_is_422_and_other_reps_and_done_steps_are_refused(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _step(db_session, rep)
    with pytest.raises(NotFound):
        await loop.create(db_session, other.user_id, draft.id, NOW)
    contact = await db_session.get(ProspectRecord, draft.contact_id)
    contact.linkedin_url = None
    await db_session.flush()
    with pytest.raises(Unprocessable, match="no address"):
        await loop.create(db_session, rep.user_id, draft.id, NOW)
    contact.linkedin_url = "https://www.linkedin.com/in/dana-ok"
    draft.status = "sent"
    await db_session.flush()
    with pytest.raises(Unprocessable):
        await loop.create(db_session, rep.user_id, draft.id, NOW)
    draft.status, draft.linkedin_confirmed_at = "approved", NOW
    await db_session.flush()
    with pytest.raises(Unprocessable):
        await loop.create(db_session, rep.user_id, draft.id, NOW)
    draft.linkedin_confirmed_at, draft.channel = None, "email"
    await db_session.flush()
    with pytest.raises(NotFound):
        await loop.create(db_session, rep.user_id, draft.id, NOW)


async def test_posted_acked_and_unreachable_move_the_ledger_and_only_for_the_owner(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    made = await loop.create(db_session, rep.user_id, (await _step(db_session, rep)).id, NOW)
    with pytest.raises(NotFound):
        await loop.posted(db_session, other.user_id, made.id, NOW)
    await loop.posted(db_session, rep.user_id, made.id, NOW)
    assert (await _row(db_session, made.id)).sent_at == NOW
    state = await loop.acked(db_session, rep.user_id, made.id, ExpectationAcked(version="0.4.9", queued=2), NOW + timedelta(seconds=1))
    assert state.status == "acked" and (await _row(db_session, made.id)).acked_at is not None
    # A late "unreachable" never undoes an ack.
    assert (await loop.unreachable(db_session, rep.user_id, made.id, NOW)).status == "acked"
    second = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Eve")).id, NOW)
    assert (await loop.unreachable(db_session, rep.user_id, second.id, NOW)).status == "unreachable"
    # An unreachable one is not live, so the same step can be expected again; a late ack revives it.
    again = await loop.create(db_session, rep.user_id, second.draft_id, NOW)
    assert again.id != second.id
    assert (await loop.acked(db_session, rep.user_id, second.id, ExpectationAcked(), NOW)).status == "unreachable"  # a newer live one exists: this one stays as it was
    assert (await _row(db_session, second.id)).acked_at == NOW
    await loop.closed(db_session, rep.user_id, again.id, NOW)
    third = await loop.create(db_session, rep.user_id, second.draft_id, NOW)
    await loop.unreachable(db_session, rep.user_id, third.id, NOW)
    assert (await loop.acked(db_session, rep.user_id, third.id, ExpectationAcked(), NOW)).status == "acked"  # nothing newer: a late ack revives it


async def test_the_open_list_is_the_reps_own_live_ones(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    mine = await loop.create(db_session, rep.user_id, (await _step(db_session, rep)).id, NOW)
    await loop.create(db_session, other.user_id, (await _step(db_session, other, "Fay")).id, NOW)
    done = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Gus")).id, NOW)
    await loop.closed(db_session, rep.user_id, done.id, NOW)
    items = (await loop.open_for(db_session, rep.user_id, NOW + timedelta(hours=1))).items
    assert [item.id for item in items] == [mine.id] and items[0].address.startswith("/in/")
    assert (await loop.open_for(db_session, rep.user_id, NOW + timedelta(hours=25))).items == []


async def test_observed_confirms_exactly_that_step_dated_when_it_was_seen_and_a_second_call_answers_already(db_session):
    rep = await rep_actor(db_session)
    one, two = await _step(db_session, rep, "Ana"), await _step(db_session, rep, "Bo")
    made = await loop.create(db_session, rep.user_id, one.id, NOW)
    await loop.create(db_session, rep.user_id, two.id, NOW)
    ack = await loop.observed(db_session, rep.user_id, made.id, SEEN, NOW)
    assert (ack.confirmed, ack.status, ack.draft_id) == (True, "confirmed", one.id)
    one, two = await _fresh(db_session, one.id), await _fresh(db_session, two.id)
    assert one.linkedin_confirmed_at is not None and one.status == "sent"
    assert two.linkedin_confirmed_at is None and two.status == "approved"
    row = await _row(db_session, made.id)
    assert (row.status, row.observed_source, row.observed_at, row.attempts) == ("confirmed", "profile_flip", WORKING - timedelta(minutes=20), 1) and row.confirmed_at == one.linkedin_confirmed_at
    again = await loop.observed(db_session, rep.user_id, made.id, SEEN, NOW + timedelta(minutes=1))
    assert (again.confirmed, again.status) == (True, "already")


async def test_observed_goes_through_the_verify_check_when_there_is_one(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, NOW)
    made = await loop.create(db_session, rep.user_id, draft.id, NOW)
    assert (await loop.observed(db_session, rep.user_id, made.id, SEEN, NOW)).status == "confirmed"
    assert (await _check(db_session, draft.id)).status == "confirmed" and (await _fresh(db_session, draft.id)).linkedin_confirmed_at is not None


async def test_another_reps_unknown_and_expired_expectations_are_refused_with_a_plain_code(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    made = await loop.create(db_session, rep.user_id, (await _step(db_session, rep)).id, NOW)
    for who, which in ((other.user_id, made.id), (rep.user_id, made.id.__class__(int=1))):
        with pytest.raises(loop.Refused) as refused:
            await loop.observed(db_session, who, which, SEEN, NOW)
        assert (refused.value.status, refused.value.code) == (404, "unknown_expectation")
    with pytest.raises(loop.Refused) as refused:
        await loop.observed(db_session, rep.user_id, made.id, SEEN, NOW + timedelta(hours=25))
    assert (refused.value.status, refused.value.code) == (410, "expired")
    assert (await _fresh(db_session, made.draft_id)).linkedin_confirmed_at is None


async def test_the_minute_expires_a_connect_after_24_hours_and_a_message_after_72(db_session):
    rep = await rep_actor(db_session)
    connect = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Ana")).id, NOW)
    message = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Bo", kind="message")).id, NOW)
    assert await loop.sweep(db_session, NOW + timedelta(hours=23)) == 0
    assert await loop.sweep(db_session, NOW + timedelta(hours=25)) == 1
    assert (await _row(db_session, connect.id)).status == "expired" and (await _row(db_session, message.id)).status == "sent"
    assert await loop.sweep(db_session, NOW + timedelta(hours=73)) == 1
    assert (await _row(db_session, message.id)).status == "expired"
    # Expired is not live: the step can be expected again.
    assert (await loop.create(db_session, rep.user_id, connect.draft_id, NOW + timedelta(hours=74))).id != connect.id


async def test_a_step_confirmed_or_closed_some_other_way_closes_its_expectation(db_session):
    rep = await rep_actor(db_session)
    confirmed = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Ana")).id, NOW)
    wordy = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Bo")).id, NOW)
    gone = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Cy")).id, NOW)
    (await _fresh(db_session, confirmed.draft_id)).linkedin_confirmed_at = NOW
    (await _fresh(db_session, wordy.draft_id)).status = "sent"
    (await _fresh(db_session, gone.draft_id)).status = "discarded"
    await db_session.flush()
    assert await loop.sweep(db_session, NOW + timedelta(minutes=1)) == 3
    assert [(await _row(db_session, e.id)).status for e in (confirmed, wordy, gone)] == ["confirmed", "closed", "closed"]
    assert (await _row(db_session, confirmed.id)).confirmed_at == NOW


async def test_the_sweep_never_raises_and_the_tick_keeps_going(db_session, monkeypatch):
    async def boom(session, now):
        raise RuntimeError("one bad row")

    monkeypatch.setattr(loop, "_sweep", boom)
    assert await loop.sweep(db_session, NOW) == 0
    result = await tick.run(db_session, NOW, allowed=False)
    assert result["linkedin_expectations_changed"] == 0 and "linkedin_not_accepted" in result  # the steps after it ran


async def test_every_existing_read_path_confirms_the_live_expectation_too(db_session):
    rep = await rep_actor(db_session)
    one, two = await _step(db_session, rep, "Ana"), await _step(db_session, rep, "Bo")
    first = await loop.create(db_session, rep.user_id, one.id, NOW)
    second = await loop.create(db_session, rep.user_id, two.id, NOW)
    await watching.confirm_draft(db_session, one, rep.user_id, one.contact_id, "connect", "sweep", NOW, NOW)
    assert (await _row(db_session, first.id)).status == "confirmed" and (await _row(db_session, first.id)).confirmed_at == NOW
    assert (await _row(db_session, second.id)).status == "sent"


async def test_a_step_with_no_expectation_behaves_exactly_as_before(db_session):
    rep = await rep_actor(db_session)
    draft = await _step(db_session, rep)
    assert await watching.confirm_draft(db_session, draft, rep.user_id, draft.contact_id, "connect", "sweep", NOW, NOW) is True
    draft = await _fresh(db_session, draft.id)
    assert draft.linkedin_confirmed_at == NOW and draft.status == "sent"
    assert (await db_session.scalars(select(_E))).all() == []
    assert await loop.sweep(db_session, NOW) == 0


async def test_the_card_carries_the_ledger_with_one_query_for_the_page(db_session):
    from sqlalchemy import event

    from gtm.modules.outreach import page

    rep = await rep_actor(db_session)
    drafts = [await _step(db_session, rep, name) for name in ("Ana", "Bo", "Cy")]
    made = await loop.create(db_session, rep.user_id, drafts[0].id, NOW)
    await loop.acked(db_session, rep.user_id, made.id, ExpectationAcked(version="0.4.9"), NOW)
    seen: list[str] = []
    engine = db_session.get_bind().sync_engine if hasattr(db_session.get_bind(), "sync_engine") else db_session.get_bind()
    listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        found = await loop_view.for_drafts(db_session, drafts)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len([s for s in seen if s.startswith("SELECT")]) == 1 and list(found) == [drafts[0].id] and found[drafts[0].id].status == "acked"
    card = await page.card_of(db_session, drafts[0].id)
    assert card.loop is not None and card.loop.acked_at is not None
    assert (await page.card_of(db_session, drafts[1].id)).loop is None
    email = OutreachDraftRecord(id=drafts[0].id, channel="email")
    assert await loop_view.for_drafts(db_session, [email]) == {}  # no LinkedIn step: no query at all


async def test_a_sales_navigator_source_and_an_unknown_one_confirm_and_are_kept_as_given(db_session):
    rep = await rep_actor(db_session)
    first = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Ana")).id, NOW)
    second = await loop.create(db_session, rep.user_id, (await _step(db_session, rep, "Bo")).id, NOW)
    assert (await loop.observed(db_session, rep.user_id, first.id, ExpectationSeen(source="sales_nav_flip"), NOW)).status == "confirmed"
    assert (await loop.observed(db_session, rep.user_id, second.id, ExpectationSeen(source="Brand_New-Word_that_is_far_too_long_x"), NOW)).status == "confirmed"
    assert (await _row(db_session, first.id)).observed_source == "sales_nav_flip"
    assert (await _row(db_session, second.id)).observed_source == "brand_newword_that_is_fa"
