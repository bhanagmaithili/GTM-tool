"""Mark sent on LinkedIn, checked by Watchtower before the campaign moves on (Rakesh, 3 Nov 2026: "it should validate if that
action is properly done"). Behind ``verify_mark_sent``; off, Mark sent is as it was."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.api.v1.endpoints import linkedin_send as linkedin_routes
from gtm.modules.linkedin_send import settings as send_settings, verify, views
from gtm.modules.outreach import actions
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.models import RunRecord
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, _item, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import email_step, rep_actor


CLIENT = "watchtower/0.3.6"


async def _on(session) -> None:
    row = await send_settings.row_of(session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    await session.flush()


async def _fresh(session, draft_id) -> OutreachDraftRecord:
    return await session.get(OutreachDraftRecord, draft_id, populate_existing=True)


async def _check(session, draft_id) -> verify.VerifyCheckRecord:
    return (await session.scalars(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft_id))).one()


async def _logged(session, contact_id) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'linkedin' ORDER BY created_at"), {"id": contact_id})).scalars())


async def _ack(session, rep, check, result, **fields) -> int:
    return await verify.acknowledge(session, rep.user_id, verify.VerifyAck(results=[verify.VerifyResult(id=check.id, result=result, **fields)]), WORKING)


async def test_mark_sent_puts_the_card_in_checking_and_asks_watchtower(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING, note="Sent on 28 Oct")
    fresh = await _fresh(db_session, draft.id)
    assert fresh.status == verify.CHECKING and fresh.send_note == verify.NO_WATCHTOWER_NOTE
    [item] = (await verify.checks_for(db_session, rep.user_id, CLIENT)).items
    assert item.action == "connect" and item.profile_url.startswith("https://linkedin.com/in/dana-")
    assert await _logged(db_session, draft.contact_id) == []  # Nothing's logged until Watchtower finds it.
    assert await _item(db_session, draft.id) is None  # A check never sends anything.


async def test_confirmed_logs_the_touch_and_the_campaign_moves_on(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert await _ack(db_session, rep, await _check(db_session, draft.id), "confirmed", seen_at=WORKING - timedelta(hours=2)) == 1
    fresh = await _fresh(db_session, draft.id)
    run = await db_session.get(RunRecord, fresh.run_id, populate_existing=True)
    assert fresh.status == "sent" and run.status == "done" and run.outcome == "sent"
    assert await _logged(db_session, draft.contact_id) == [verify.CONFIRMED_TEXT]  # Never the drafted words.


async def test_the_reps_note_is_what_is_logged(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING, note="  Sent   on 28 Oct ")
    await _ack(db_session, rep, await _check(db_session, draft.id), "confirmed")
    assert await _logged(db_session, draft.contact_id) == ["Sent on 28 Oct"]


async def test_not_found_brings_the_card_back_tells_the_rep_and_counts(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    await _ack(db_session, rep, await _check(db_session, draft.id), "not_found")
    fresh = await _fresh(db_session, draft.id)
    assert fresh.status == "draft" and fresh.send_note == verify.NOT_FOUND_NOTE
    bells = (await db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = :kind"), {"id": rep.user_id, "kind": verify.NOT_FOUND_BELL})).scalar()
    assert bells == 1
    overview = await views.overview(db_session, can_edit=True, now=WORKING)
    assert next(person for person in overview.people if person.user.id == rep.user_id).marked_not_found_week == 1  # For admins.


async def test_any_cant_check_keeps_checking_until_the_48_hours_are_up(db_session):
    # Rakesh, 5 Nov: cant_check retries continue until the 48 hours are up; then it's done on the rep's word.
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = await _check(db_session, draft.id)
    await _ack(db_session, rep, check, "cant_check", detail="not_logged_in")
    assert (await _fresh(db_session, draft.id)).status == verify.CHECKING
    assert (await db_session.get(verify.VerifyCheckRecord, check.id, populate_existing=True)).retries == 1
    assert await verify.expire(db_session, WORKING + timedelta(hours=48)) == 1
    assert (await _fresh(db_session, draft.id)).status == "sent"


async def test_no_answer_in_48_hours_is_done_on_the_reps_word_and_says_so(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING, note="Sent from my phone")
    # 47 clock hours (a weekend counts): still checking.
    assert await verify.expire(db_session, WORKING + timedelta(hours=47)) == 0
    assert (await _fresh(db_session, draft.id)).status == verify.CHECKING
    assert await verify.expire(db_session, WORKING + timedelta(hours=48)) == 1
    fresh = await _fresh(db_session, draft.id)
    run = await db_session.get(RunRecord, fresh.run_id, populate_existing=True)
    assert fresh.status == "sent" and fresh.sent_at == WORKING and run.status == "done" and run.outcome == "sent"  # The campaign moves on.
    check = await db_session.get(verify.VerifyCheckRecord, (await _check(db_session, draft.id)).id, populate_existing=True)
    assert check.status == verify.UNCHECKED
    [logged] = list((await db_session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'linkedin'"), {"id": draft.contact_id})).scalars())
    assert logged == "Marked sent by Ada Rep; not checked by Watchtower within 48 hours. Sent from my phone"
    # Not twice.
    assert await verify.expire(db_session, WORKING + timedelta(hours=72)) == 0


async def test_an_approved_card_comes_back_to_approve_again_when_not_found(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, "Mo")
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = await _check(db_session, draft.id)
    assert check.prev_status == "approved"
    await _ack(db_session, rep, check, "not_found")
    fresh = await _fresh(db_session, draft.id)
    assert fresh.status == "draft" and fresh.approved_at is None  # As any LinkedIn card that comes back (queue.back_to_rep).


async def test_a_message_step_is_checked_as_a_message(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Lu", body="Thanks for connecting.")
    draft.channel = "linkedin_message"
    await db_session.flush()
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert (await _check(db_session, draft.id)).action == "message"


async def test_another_reps_watchtower_cant_answer_the_check(db_session):
    await _on(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert await _ack(db_session, other, await _check(db_session, draft.id), "confirmed") == 0
    assert (await _fresh(db_session, draft.id)).status == verify.CHECKING


async def test_another_rep_cant_mark_it_sent(db_session):
    await _on(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Kai")
    with pytest.raises((Forbidden, NotFound)):
        await actions.mark_sent(db_session, other, draft.id, WORKING)
    assert (await _fresh(db_session, draft.id)).status == "draft"


async def test_an_email_step_isnt_checked(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Eve", steps=[email_step(0)], body="Hi Eve")
    with pytest.raises(Unprocessable):
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert (await db_session.scalars(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id))).first() is None


@pytest.mark.usefixtures("verify_off")
async def test_off_mark_sent_is_as_it_was(db_session):
    rep = await rep_actor(db_session)
    assert not await verify.is_on(db_session)
    draft = await _campaign_step(db_session, rep)
    with pytest.raises(Unprocessable, match="Approve it first"):
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
    approved = await _approved(db_session, rep, "Ana")
    await actions.mark_sent(db_session, rep, approved.id, WORKING)
    assert (await _fresh(db_session, approved.id)).status == "sent"
    assert (await db_session.scalars(select(verify.VerifyCheckRecord))).first() is None


@pytest.mark.parametrize("code", verify.RETRY_LATER)
async def test_rate_limited_or_page_changed_tries_again_and_doesnt_count(db_session, code):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = await _check(db_session, draft.id)
    await _ack(db_session, rep, check, "cant_check", detail=code, checked_at=WORKING, watchtower_version="0.3.6")
    assert (await _fresh(db_session, draft.id)).status == verify.CHECKING
    again = await db_session.get(verify.VerifyCheckRecord, check.id, populate_existing=True)
    assert again.retries == 1 and again.checked_at == WORKING and again.watchtower_version == "0.3.6"
    assert [item.id for item in (await verify.checks_for(db_session, rep.user_id, CLIENT)).items] == [check.id]  # Served again.
    overview = await views.overview(db_session, can_edit=True, now=WORKING)
    assert next(person for person in overview.people if person.user.id == rep.user_id).marked_not_found_week == 0


async def test_ten_a_poll_and_only_for_watchtower_036_on(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    for n in range(12):
        draft = await _campaign_step(db_session, rep, f"P{n}")
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
    items = (await verify.checks_for(db_session, rep.user_id, CLIENT)).items
    assert len(items) == verify.PER_POLL and all(item.contact_name for item in items)
    assert (await verify.checks_for(db_session, rep.user_id, "watchtower/0.3.5")).items == []
    assert (await verify.checks_for(db_session, rep.user_id, None)).items == []


async def test_with_the_check_on_the_interim_connect_mark_sent_only_checks(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_connect_sent(db_session, rep, draft.id, WORKING)
    assert (await _fresh(db_session, draft.id)).status == verify.CHECKING
    assert await _item(db_session, draft.id) is None  # Nothing queued to send.


async def test_an_ack_for_a_check_already_closed_is_a_quiet_no_op(db_session):
    # Claude (Agent Studio), 5 Nov: Watchtower may answer a check the 48-hour rule has already closed. That's a 200, and nothing changes.
    await _on(db_session)
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = await _check(db_session, draft.id)
    assert await verify.expire(db_session, WORKING + timedelta(hours=48)) == 1
    body = verify.VerifyAck(results=[
        {"id": check.id, "result": "not_found"}, {"id": uuid.uuid4(), "result": "confirmed"},
        # Longer than we keep: trimmed, never refused.
        {"id": uuid.uuid4(), "result": "cant_check", "detail": "x" * 500, "watchtower_version": "watchtower/0.3.7-" + "y" * 60},
    ])  # fmt: skip
    late = await linkedin_routes.linkedin_verify_checks_ack(body, db_session, rep.user_id)
    assert late == verify.VerifyAcked(taken=0)
    fresh = await _fresh(db_session, draft.id)
    assert fresh.status == "sent"  # Done on the rep's word stays done.
    assert (await db_session.get(verify.VerifyCheckRecord, check.id, populate_existing=True)).status == verify.UNCHECKED


async def _marked(session, rep, count: int) -> None:
    for n in range(count):
        draft = await _campaign_step(session, rep, f"P{n}")
        await actions.mark_sent(session, rep, draft.id, WORKING)


async def test_a_paused_rep_is_served_no_verify_items(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 3)
    row = await send_settings.rep_of(db_session, rep.user_id)
    row.paused_until = WORKING + timedelta(hours=2)
    await db_session.commit()
    assert (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING)).items == []  # paused: nothing, though they were created in the pause
    assert len((await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING + timedelta(hours=3))).items) == 3  # and again when it ends


async def test_each_item_is_served_once_in_ten_minutes_and_silence_is_never_a_reason_to_stop(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 12)
    first = {item.id for item in (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING)).items}
    second = {item.id for item in (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING + timedelta(minutes=1))).items}
    assert len(first) == 10 and len(second) == 2 and not first & second  # the other two, not the same ten
    assert (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING + timedelta(minutes=5))).items == []  # not before 10 minutes
    third = {item.id for item in (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING + timedelta(minutes=12))).items}
    assert len(third) == 10 and third == first  # the least recently served go first
    for hours in range(4, 40, 2):  # Watchtower says nothing when it can't answer: no cap, however long
        assert (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING + timedelta(hours=hours))).items
    checks = (await db_session.scalars(select(verify.VerifyCheckRecord))).all()
    assert all(check.status == verify.CHECKING for check in checks)  # still settled by the 48 hours or the week


async def test_an_item_with_no_public_profile_address_is_not_served_and_the_rest_carry_it(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 2)
    checks = (await db_session.scalars(select(verify.VerifyCheckRecord).order_by(verify.VerifyCheckRecord.created_at))).all()
    checks[0].profile_url = "https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH,xyz"  # a Sales Navigator address can't be answered
    await db_session.commit()
    [item] = (await verify.checks_for(db_session, rep.user_id, CLIENT, WORKING)).items
    assert item.id == checks[1].id and item.person_url.startswith("https://www.linkedin.com/in/")


async def test_an_ack_the_crm_refuses_is_logged_for_annie(db_session):
    await _on(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    check = await _check(db_session, draft.id)
    gone = verify.VerifyResult(id=uuid.uuid4(), result="confirmed", watchtower_version="0.3.8")
    await verify.acknowledge(db_session, rep.user_id, verify.VerifyAck(results=[gone]), WORKING)
    await _ack(db_session, other, check, "not_found")  # someone else's check
    taken = await _ack(db_session, rep, check, "confirmed", seen_at=WORKING, checked_at=WORKING)
    again = await _ack(db_session, rep, check, "confirmed")  # already settled
    rows = (await db_session.execute(text("SELECT rep_user_id, kind, result, detail, version FROM linkedin_watchtower_diag ORDER BY created_at, detail"))).all()
    assert (taken, again) == (1, 0)
    assert sorted((row.rep_user_id, row.kind, row.result, row.detail) for row in rows) == sorted([
        (rep.user_id, "verify_ack", "refused", "unknown_check confirmed"), (other.user_id, "verify_ack", "refused", "not_yours not_found"), (rep.user_id, "verify_ack", "refused", "already_resolved confirmed"),
    ])  # fmt: skip
    assert {row.version for row in rows if row.detail.startswith("unknown")} == {"0.3.8"}


async def test_a_watchtower_that_only_reads_is_served_every_poll_and_up_to_fifty_so_its_quick_answer_finds_them(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 12)
    read_only = "watchtower/0.4.0"
    first = {item.id for item in (await verify.checks_for(db_session, rep.user_id, read_only, WORKING)).items}
    again = {item.id for item in (await verify.checks_for(db_session, rep.user_id, read_only, WORKING + timedelta(minutes=1))).items}
    assert len(first) == 12 and again == first  # all of them, and again a minute later
    assert (await verify.checks_for(db_session, rep.user_id, read_only, WORKING + timedelta(minutes=1, seconds=5))).items == []  # not twice in 30 seconds


async def test_a_check_whose_draft_is_gone_is_closed_at_once_and_one_already_confirmed_another_way_is_settled_from_it(db_session):
    await _on(db_session)
    rep = await rep_actor(db_session)
    dead, seen, waiting = await _campaign_step(db_session, rep, "Dead"), await _campaign_step(db_session, rep, "Seen"), await _campaign_step(db_session, rep, "Waiting")
    for draft in (dead, seen, waiting):
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
    (await _fresh(db_session, dead.id)).status = "discarded"
    await db_session.flush()
    check = await _check(db_session, seen.id)
    await db_session.execute(text("INSERT INTO linkedin_confirmation (id, rep_user_id, contact_id, kind, source, at) VALUES (gen_random_uuid(), :r, :c, 'connect', 'sweep', :at)"), {"r": rep.user_id, "c": seen.contact_id, "at": check.since_at + timedelta(hours=1)})
    await db_session.execute(text("INSERT INTO linkedin_confirmation (id, rep_user_id, contact_id, kind, source, at) VALUES (gen_random_uuid(), :r, :c, 'connect', 'sweep', :at)"), {"r": rep.user_id, "c": waiting.contact_id, "at": check.since_at - timedelta(days=2)})  # before the step: not its
    assert await verify.reconcile(db_session, WORKING + timedelta(hours=2)) == 2
    assert (await _check(db_session, dead.id)).status == "gone" and (await _check(db_session, seen.id)).status == "confirmed" and (await _check(db_session, waiting.id)).status == verify.CHECKING
    assert (await _fresh(db_session, seen.id)).status == "sent"
    assert await _logged(db_session, dead.contact_id) == [] and (await _fresh(db_session, dead.id)).status == "discarded"  # closing a dead check marks nothing as sent
    assert (await db_session.execute(text("SELECT count(*) FROM linkedin_confirmation WHERE contact_id = :c"), {"c": seen.contact_id})).scalar() == 1  # not counted twice
    assert await verify.reconcile(db_session, WORKING + timedelta(hours=2)) == 0


async def test_every_poll_refreshes_the_stored_version_not_only_the_last_client(db_session):
    from gtm.modules.linkedin_send import queue

    rep = await rep_actor(db_session)
    who = await send_settings.rep_of(db_session, rep.user_id)
    who.watchtower_version = "0.4.3"  # what an old diag report left behind
    await db_session.flush()
    await views.config_for(db_session, rep.user_id, None, "watchtower/0.4.6", WORKING)
    assert (who.last_client, who.watchtower_version) == ("watchtower/0.4.6", "0.4.6")
    who.watchtower_version = "0.4.3"
    await queue.next_items(db_session, rep.user_id, 5, WORKING, client="watchtower/0.4.6")
    assert who.watchtower_version == "0.4.6"
    who.watchtower_version = "0.4.3"
    await verify.checks_for(db_session, rep.user_id, "watchtower/0.4.6", WORKING)
    assert who.watchtower_version == "0.4.6"
