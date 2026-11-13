"""Watchtower 0.3.9 confirms the rep's LinkedIn steps from their own screen (Rakesh, 5 Nov): observed, the sent-invitations read and the
message monitor confirm an open step; only prospects are matched; everyone else is dropped unstored; and the people see what was confirmed."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import settings as send_settings, verify, versions, views, watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation, ObservedBody, ObservedEvent, SweepBody, SweepInvite
from gtm.modules.outreach import actions, page
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.asyncio

CAP = 100  # statements; the request takes about 35 for the report and 43 for the queue, so this catches a loop of queries, not a slow minute
THREAD = "https://www.linkedin.com/messaging/thread/2-ABCdef123/"


async def _message_step(session, rep, name: str = "Dana") -> OutreachDraftRecord:
    """A message step due now (the sequence's first step is the connect, so the card is turned into the message that follows it)."""
    draft = await _campaign_step(session, rep, name)
    draft.channel = "linkedin_message"
    await session.flush()
    return draft


async def _contact(session, draft) -> ProspectRecord:
    return await session.get(ProspectRecord, draft.contact_id)


async def _status(session, draft_id) -> str:
    return (await session.get(OutreachDraftRecord, draft_id, populate_existing=True)).status


async def _logged(session, contact_id) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'linkedin' ORDER BY created_at"), {"id": contact_id})).scalars())


async def _confirmations(session) -> list[tuple[str, str]]:
    return [tuple(row) for row in (await session.execute(text("SELECT kind, source FROM linkedin_confirmation ORDER BY at, source"))).all()]


async def test_a_pending_flip_on_the_reps_page_confirms_their_open_connect_step_once(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    stranger = ObservedEvent(kind="connect_pending", linkedin_url="https://www.linkedin.com/in/nobody-we-know", observed_at=WORKING.isoformat())

    done = await watching.observed(db_session, rep.user_id, ObservedBody(events=[
        ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url, observed_at=WORKING.isoformat(), source="rep_page"), stranger, ObservedEvent(kind="connected", linkedin_url=contact.linkedin_url),
    ]), WORKING)  # fmt: skip

    assert (done.received, done.confirmed, done.ignored) == (3, 1, 2)  # the stranger and another kind are dropped, only counted
    assert await _status(db_session, draft.id) == "sent"
    assert await _logged(db_session, contact.id) == [watching.SEEN_PENDING]
    assert await _confirmations(db_session) == [("connect", "observed")]
    again = await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), WORKING)
    assert again.confirmed == 0 and len(await _confirmations(db_session)) == 1  # nothing is open the second time


async def test_it_settles_a_check_that_was_already_asked_for(db_session):
    await send_settings.row_of(db_session)
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING, note="Sent today")
    contact = await _contact(db_session, draft)

    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), WORKING)

    check = (await db_session.scalars(select(verify.VerifyCheckRecord))).one()
    assert (check.status, await _status(db_session, draft.id)) == ("confirmed", "sent")
    assert await _confirmations(db_session) == [("connect", "observed")]


async def test_the_sent_invitations_page_confirms_those_in_it_and_absence_proves_nothing(db_session):
    rep = await rep_actor(db_session)
    listed, absent = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar")
    dana, omar = await _contact(db_session, listed), await _contact(db_session, absent)

    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), total=40, read_count=38, source="rep_page", invites=[
        SweepInvite(linkedin_url=dana.linkedin_url, sent_days_ago=3), SweepInvite(linkedin_url="https://www.linkedin.com/in/someone-else", sent_days_ago=9),
    ]), WORKING)  # fmt: skip

    assert (done.received, done.confirmed, done.ignored) == (2, 1, 1)
    assert (await _status(db_session, listed.id), await _status(db_session, absent.id)) == ("sent", "draft")
    assert omar.linkedin_url not in " ".join(await _logged(db_session, omar.id))
    stored = await send_settings.rep_of(db_session, rep.user_id)
    assert (stored.sweep_total, stored.sweep_read_count) == (40, 38)  # of the list itself, only the counts are kept


async def test_the_monitor_keeps_a_prospects_thread_address_clears_a_sent_message_and_drops_everyone_else_unstored(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep)
    contact = await _contact(db_session, draft)
    secret = "My salary is 90k and my wife's name is Priya"

    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[
        MonitorConversation(thread_url=THREAD, person_name="Dana Lee", person_url=contact.linkedin_url, new_sent=["Thanks Dana, here is the deck"], observed_at=WORKING.isoformat()),
        MonitorConversation(thread_url="https://www.linkedin.com/messaging/thread/2-ZZZ/", person_name="My Cousin", person_url="https://www.linkedin.com/in/my-cousin", new_sent=[secret],
                            messages=[{"direction": "received", "sent_label": "Mon", "text": secret}]),
    ]), WORKING)  # fmt: skip

    assert (done.received, done.matched, done.dropped, done.cleared) == (2, 1, 1, 1)
    assert await _status(db_session, draft.id) == "sent"
    refreshed = await db_session.get(ProspectRecord, contact.id, populate_existing=True)
    assert (refreshed.linkedin_thread_url, refreshed.linkedin_thread_rep_id) == (THREAD, rep.user_id)
    assert await _logged(db_session, contact.id) == [verify.SEEN_TEXT]  # what Watchtower saw, not the rep's words
    assert await _confirmations(db_session) == [("message", "monitor")]
    # The cousin isn't a prospect: nothing of them or their text is in any table.
    dumped = (await db_session.execute(text("SELECT activities::text FROM activities UNION ALL SELECT linkedin_watchtower_diag::text FROM linkedin_watchtower_diag UNION ALL SELECT contacts::text FROM contacts"))).scalars().all()
    assert not any(secret in row or "my-cousin" in row or "ZZZ" in row for row in dumped)
    assert (await send_settings.rep_of(db_session, rep.user_id)).monitor_last_at == WORKING


async def test_only_a_linkedin_thread_address_is_kept(db_session):
    rep = await rep_actor(db_session)
    contact = await _contact(db_session, await _campaign_step(db_session, rep))
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(thread_url="https://evil.example/messaging/thread/2-x/", person_url=contact.linkedin_url)]), WORKING)
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_thread_url is None


async def test_a_message_steps_open_link_lands_in_the_known_thread_for_the_sender_only(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _message_step(db_session, rep)
    contact = await _contact(db_session, draft)
    assert (await page.card_of(db_session, draft.id)).contact.thread_url is None
    await watching.monitor(db_session, other.user_id, MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=contact.linkedin_url)]), WORKING)
    assert (await page.card_of(db_session, draft.id)).contact.thread_url is None  # someone else's conversation isn't theirs to open
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=contact.linkedin_url)]), WORKING)
    assert (await page.card_of(db_session, draft.id)).contact.thread_url == THREAD


async def test_the_48_hours_are_only_for_a_rep_with_no_watchtower_and_a_week_for_one_with_it(db_session):
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    quiet, live = await rep_actor(db_session), await rep_actor(db_session)
    marked = {}
    for rep in (quiet, live):
        draft = await _campaign_step(db_session, rep)
        await actions.mark_sent(db_session, rep, draft.id, WORKING)
        marked[rep.user_id] = draft.id
    (await db_session.get(OutreachDraftRecord, marked[live.user_id])).linkedin_clicked_at = WORKING  # opened from the CRM, so Watchtower had a tab to watch: it gets the week
    assert (await db_session.get(OutreachDraftRecord, marked[quiet.user_id])).send_note == verify.NO_WATCHTOWER_NOTE  # the card says why
    watchtower = await send_settings.rep_of(db_session, live.user_id)
    watchtower.watchtower_seen_at, watchtower.watchtower_version = WORKING + timedelta(hours=47), "0.3.9"

    assert await verify.expire(db_session, WORKING + timedelta(hours=49)) == 1  # the rep with no Watchtower goes on their word
    assert (await _status(db_session, marked[quiet.user_id]), await _status(db_session, marked[live.user_id])) == ("sent", "checking")
    watchtower.watchtower_seen_at = WORKING + timedelta(days=6, hours=23)
    assert await verify.expire(db_session, WORKING + timedelta(days=7, hours=1)) == 1  # and after a week of silence, so does the other
    assert versions.running_read_only(WORKING, "watchtower/0.3.9", WORKING + timedelta(days=2)) and not versions.running_read_only(WORKING, "watchtower/0.3.8", WORKING)


async def test_the_card_shows_the_monitor_the_minimum_and_how_many_were_confirmed(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), WORKING)
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[]), WORKING)
    watchtower = await send_settings.rep_of(db_session, rep.user_id)
    watchtower.watchtower_version = "0.3.9"

    overview = await views.overview(db_session, can_edit=True, now=WORKING + timedelta(hours=1))
    [shown] = [person for person in overview.people if person.user.id == rep.user_id]
    assert (shown.monitor_last_at.replace(tzinfo=None), shown.running_read_only, shown.confirmed_today, shown.confirmed_week, overview.read_only_min_version) == (WORKING, True, 1, 1, "0.3.9")
    later = await views.overview(db_session, can_edit=True, now=WORKING + timedelta(days=2))
    assert [(person.confirmed_today, person.confirmed_week) for person in later.people if person.user.id == rep.user_id] == [(0, 1)]


def _on_the_page(review) -> set:
    groups = (review.replies, review.due_today, review.overdue, review.approved, review.upcoming, review.waiting_for_watchtower, review.needs_you)
    return {card.id for group in groups for card in group}


async def test_a_click_makes_the_step_waiting_for_linkedin_at_once_and_a_report_confirms_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    assert (await page.card_of(db_session, draft.id)).linkedin_state is None

    card = await actions.linkedin_opened(db_session, rep, draft.id, WORKING)
    again = await actions.linkedin_opened(db_session, rep, draft.id, WORKING + timedelta(minutes=5))
    assert (card.linkedin_state, card.linkedin_clicked_at.replace(tzinfo=None), card.status) == ("waiting_for_linkedin", WORKING, "draft")  # the step itself doesn't move
    assert again.linkedin_clicked_at.replace(tzinfo=None) == WORKING  # the first click is kept
    assert card.linkedin_running is False  # no Watchtower reporting for this rep yet

    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), WORKING + timedelta(seconds=3))
    done = await page.card_of(db_session, draft.id)
    assert (done.linkedin_state, done.status, done.linkedin_confirmed_at.replace(tzinfo=None)) == ("confirmed", "sent", WORKING + timedelta(seconds=3))


async def test_an_approved_step_opened_by_hand_keeps_asking_until_it_is_confirmed(db_session):
    """Approve and open link: opening is not sending. No queue item, so the step is approved and clicked; it stays in the rep's due or overdue list (not Approved) so the
    nudge goes on, saying it waits for Watchtower, and leaves for Sent today once confirmed (Rakesh, 12 Nov)."""
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    draft.status, draft.approved_by, draft.approved_at = "approved", rep.user_id, WORKING
    await db_session.flush()
    await actions.linkedin_opened(db_session, rep, draft.id, WORKING)

    later = WORKING + timedelta(days=5)
    before = await page.build(db_session, rep, None, None, later)
    shown = {card.id: card for card in [*before.due_today, *before.overdue]}
    assert draft.id in shown and draft.id not in {card.id for card in before.approved}
    assert (shown[draft.id].status, shown[draft.id].linkedin_state, shown[draft.id].watchtower) == ("approved", "waiting_for_linkedin", None)

    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), later)
    after = await page.build(db_session, rep, None, None, later)
    assert draft.id not in _on_the_page(after)
    assert draft.id in {card.id for card in after.sent_today}


def _on_the_page_except_approved(review) -> set:
    groups = (review.replies, review.due_today, review.overdue, review.upcoming, review.waiting_for_watchtower, review.needs_you)
    return {card.id for group in groups for card in group}


async def test_only_an_open_linkedin_step_can_be_opened(db_session):
    from gtm.platform.errors import Unprocessable

    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    draft.channel = "email"
    await db_session.flush()
    with pytest.raises(Unprocessable):
        await actions.linkedin_opened(db_session, rep, draft.id, WORKING)
    draft.channel, draft.status = "linkedin_connect", "sent"
    await db_session.flush()
    with pytest.raises(Unprocessable):
        await actions.linkedin_opened(db_session, rep, draft.id, WORKING)


async def test_the_delay_from_a_click_to_the_step_leaving_the_queue_for_one_connect_and_one_message(db_session):
    """Counted, as the request goes: the click, Watchtower's report (matched, cleared and committed in that same request), and the queue after it.
    Statements are counted, not seconds: a clock fails under CI load, while a statement count only moves when the code does."""
    from sqlalchemy import event

    rep = await rep_actor(db_session)
    connect, message = await _campaign_step(db_session, rep, "Dana"), await _message_step(db_session, rep, "Omar")
    people = {connect.id: await _contact(db_session, connect), message.id: await _contact(db_session, message)}
    await db_session.commit()
    assert {connect.id, message.id} <= _on_the_page(await page.build(db_session, rep, None, None, WORKING))
    counts = {}
    statements = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    for draft, report in (
        (connect, lambda: watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=people[connect.id].linkedin_url)]), WORKING)),
        (message, lambda: watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=people[message.id].linkedin_url, new_sent=["hello"])]), WORKING)),
    ):  # fmt: skip
        start = len(statements)
        await actions.linkedin_opened(db_session, rep, draft.id, WORKING)
        clicked = len(statements)
        await report()
        reported = len(statements)
        left = draft.id not in _on_the_page(await page.build(db_session, rep, None, None, WORKING))
        counts[draft.channel] = (clicked - start, reported - clicked, len(statements) - reported)
        assert left, f"{draft.channel} is still in the queue after its report"
    print(f"click, report, queue (statements): {counts}")
    assert all(report < CAP and queue < CAP for _click, report, queue in counts.values()), counts


async def test_verify_checks_answer_with_an_empty_list_and_cheaply_when_nothing_is_open(db_session):
    """Statements are counted, not seconds: a clock fails at random on a loaded box, a statement count only moves when the code does."""
    from sqlalchemy import event

    rep = await rep_actor(db_session)
    statements: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()

    def count(*args):
        statements.append(args[2])

    event.listen(engine, "before_cursor_execute", count)
    try:
        empty = await verify.checks_for(db_session, rep.user_id, "watchtower/0.3.9", WORKING)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert empty.items == [] and len(statements) <= 8, statements  # nothing open: the rep row, the open-checks read and the commit
    assert (await send_settings.rep_of(db_session, rep.user_id)).watchtower_seen_at == WORKING  # and it counts as heard from


async def _activities(session, contact_id) -> list[tuple[str, dict]]:
    return [(row.content, row.metadata) for row in (await session.execute(text("SELECT content, metadata FROM activities WHERE contact_id = :id AND type = 'linkedin' ORDER BY created_at"), {"id": contact_id})).all()]


async def test_the_monitor_keeps_what_the_rep_sent_by_hand_and_the_reply_once_on_the_labels_day(db_session):
    from gtm.modules.linkedin_send import labels

    rep = await rep_actor(db_session)
    contact = await _contact(db_session, await _campaign_step(db_session, rep))
    typed = "Thanks for the intro, Dana: here is the pricing sheet we discussed"
    seen = WORKING.replace(hour=15)
    conversation = MonitorConversation(thread_url=THREAD, person_url=contact.linkedin_url, observed_at=seen.isoformat(), messages=[
        {"direction": "sent", "sent_label": "Mon", "text": typed}, {"direction": "received", "sent_label": "Mon", "text": "Great, thanks"}, {"direction": "sent", "sent_label": "Oct 1", "text": "old"},
    ])  # fmt: skip

    for _ in range(3):  # a rep reopens it, a catch-up sends it again
        await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[conversation]), seen)

    kept = {meta["event"]: (words, meta) for words, meta in await _activities(db_session, contact.id)}
    assert set(kept) == {"linkedin_message", "reply_received"}  # what the rep sent, and what they replied (handled like any reply)
    words, meta = kept["linkedin_message"]
    assert words == typed and meta["approximate"] is True and meta["backfilled"] is True  # a prospect's own message is kept as the text (Rakesh, 5 Nov)
    assert kept["reply_received"][0] == "Great, thanks"
    day = labels.day_of("Mon", seen)
    assert (await db_session.scalar(text("SELECT created_at::date FROM activities WHERE contact_id = :id AND metadata->>'event' = 'linkedin_message'"), {"id": contact.id})) == day  # Oct 1 is past 14 days
    keys = (await db_session.execute(text("SELECT key FROM linkedin_observed_key"))).scalars().all()
    assert len(keys) == 2 and typed not in " ".join(keys) and all(len(key) == 64 for key in keys)  # the key table holds only hashes
    assert (await send_settings.rep_of(db_session, rep.user_id)).backfilled == 2


async def test_a_pending_invitation_with_no_step_is_a_connect_touch_on_its_day_once_and_never_beside_the_crms_own(db_session):
    rep = await rep_actor(db_session)
    by_hand, ours = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar")
    hand_contact, our_contact = await _contact(db_session, by_hand), await _contact(db_session, ours)
    await db_session.execute(text("DELETE FROM outreach_draft WHERE id = :id"), {"id": by_hand.id})  # no step for Dana: she was invited by hand
    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=our_contact.linkedin_url)]), WORKING)

    body = SweepBody(read_at=WORKING.isoformat(), total=2, read_count=2, invites=[SweepInvite(linkedin_url=hand_contact.linkedin_url, sent_days_ago=3), SweepInvite(linkedin_url=our_contact.linkedin_url, sent_days_ago=0)])
    for _ in range(2):
        await watching.sweep(db_session, rep.user_id, body, WORKING)

    [(_, hand)] = await _activities(db_session, hand_contact.id)
    assert hand["approximate"] is True and (await db_session.scalar(text("SELECT created_at::date FROM activities WHERE contact_id = :id"), {"id": hand_contact.id})) == (WORKING - timedelta(days=3)).date()
    assert len(await _activities(db_session, our_contact.id)) == 1  # the CRM's own confirmed step is the one touch
    assert (await send_settings.rep_of(db_session, rep.user_id)).sweep_received == 2


def test_labels_give_the_day_they_name():
    from datetime import date, datetime

    from gtm.modules.linkedin_send.labels import day_of

    thursday = datetime(2026, 11, 5, 10, 0)
    assert [day_of(label, thursday) for label in ("Today", "Yesterday", "Mon", "Thu", "Nov 3", "Dec 25", "3 days ago", "2 hours ago", "1 week ago", "", "soon")] == [
        date(2026, 11, 5), date(2026, 11, 4), date(2026, 11, 2), date(2026, 10, 29), date(2026, 11, 3), date(2025, 12, 25), date(2026, 11, 2), date(2026, 11, 5), date(2026, 10, 29), None, None,
    ]  # fmt: skip
    # Today's Messaging row shows only its clock time (the real page, 13 Nov): that is today.
    assert [day_of(label, thursday) for label in ("12:13 AM", "9:05 pm", "14:30")] == [date(2026, 11, 5)] * 3


async def test_the_catch_up_status_counts_what_has_come_in_and_says_when_nothing_has(db_session):
    from gtm.modules.linkedin_send import catch_up

    rep = await rep_actor(db_session)
    contact = await _contact(db_session, await _campaign_step(db_session, rep))
    assert (await catch_up.status(db_session, rep.user_id, WORKING)).reported is False  # the empty state
    await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), total=9, read_count=9, invites=[SweepInvite(linkedin_url=contact.linkedin_url, sent_days_ago=1)]), WORKING)
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url=contact.linkedin_url), MonitorConversation(person_url="https://www.linkedin.com/in/stranger")]), WORKING)
    (await send_settings.rep_of(db_session, rep.user_id)).watchtower_version = "0.3.9"

    done = await catch_up.status(db_session, rep.user_id, WORKING + timedelta(hours=1))
    assert (done.reported, done.version, done.running, done.monitor_on, done.invitations_received, done.conversations_received, done.conversations_matched) == (True, "0.3.9", True, True, 1, 2, 1)
    assert (await catch_up.status(db_session, rep.user_id, WORKING + timedelta(days=4))).monitor_on is False


async def test_the_open_steps_are_the_reps_own_unconfirmed_ones_and_mark_sent_and_redo_settle_or_put_back(db_session):
    from gtm.modules.linkedin_send import catch_up
    from gtm.platform.errors import NotFound, Unprocessable

    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    marked, opened, theirs = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar"), await _campaign_step(db_session, other, "Eve")
    await actions.mark_sent(db_session, rep, marked.id, WORKING)
    await actions.linkedin_opened(db_session, rep, opened.id, WORKING)

    items = {item.step_id: item.reason for item in (await catch_up.open_steps(db_session, rep.user_id)).items}
    assert items == {marked.id: "marked_sent_not_seen", opened.id: "opened_not_seen"}  # not the other rep's

    await catch_up.redo(db_session, rep.user_id, marked.id, WORKING)
    assert (await _status(db_session, marked.id)) == "draft"  # back as before Mark sent
    await catch_up.mark_sent(db_session, rep.user_id, opened.id, "Ada Rep", WORKING)
    assert await _status(db_session, opened.id) == "sent" and "Marked sent by Ada Rep; not seen by Watchtower" in await _logged(db_session, (await _contact(db_session, opened)).id)
    assert [item.step_id for item in (await catch_up.open_steps(db_session, rep.user_id)).items] == []
    with pytest.raises(NotFound):
        await catch_up.mark_sent(db_session, rep.user_id, theirs.id, "Ada Rep", WORKING)
    with pytest.raises(Unprocessable):
        await catch_up.redo(db_session, rep.user_id, opened.id, WORKING)


async def test_the_prospects_delivery_list_carries_the_same_linkedin_state(db_session):
    from gtm.modules.outreach import deliveries

    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    await actions.linkedin_opened(db_session, rep, draft.id, WORKING)
    draft.approved_at = WORKING
    await db_session.flush()
    [step] = (await deliveries.for_contact(db_session, contact.id)).steps
    assert (step.linkedin_state, step.linkedin_running) == ("waiting_for_linkedin", False)
    watchtower = await send_settings.rep_of(db_session, rep.user_id)
    watchtower.watchtower_seen_at, watchtower.watchtower_version = WORKING, "0.3.9"
    await watching.observed(db_session, rep.user_id, ObservedBody(events=[ObservedEvent(kind="connect_pending", linkedin_url=contact.linkedin_url)]), WORKING)
    watchtower.watchtower_seen_at = utc_now_naive()  # observed() stamps WORKING; deliveries.for_contact asks "is it running?" of the real clock
    await db_session.flush()
    [done] = (await deliveries.for_contact(db_session, contact.id)).steps
    assert (done.linkedin_state, done.linkedin_running, done.state) == ("confirmed", True, "done_by_hand")


async def _no_address(session, draft, *, address: str | None) -> ProspectRecord:
    """A prospect with no usable /in/ address: none at all, or a Sales Navigator one."""
    contact = await _contact(session, draft)
    contact.first_name, contact.last_name, contact.linkedin_url = "Dana", "Lee", address
    await session.flush()
    return contact


def _acme(session, draft_contact: ProspectRecord):
    return session.execute(text("UPDATE companies SET name = 'Acme Payroll' WHERE id = :id"), {"id": draft_contact.company_id})


async def test_a_prospect_with_no_usable_address_is_matched_by_exact_name_and_company_and_the_address_is_saved(db_session):
    rep = await rep_actor(db_session)
    first = await _campaign_step(db_session, rep, "Dana")
    contact = await _no_address(db_session, first, address="https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH,xyz")
    await _acme(db_session, contact)
    sweep_row = SweepInvite(linkedin_url="https://www.linkedin.com/in/dana-lee-123", person_name="Dana  Lée", headline="VP Services at Acme Payroll", sent_days_ago=2)

    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), total=1, read_count=1, invites=[sweep_row]), WORKING)

    assert (done.matched, done.confirmed, done.dropped) == (1, 1, 0) and await _status(db_session, first.id) == "sent"
    saved = await db_session.get(ProspectRecord, contact.id, populate_existing=True)
    assert saved.linkedin_url == "https://www.linkedin.com/in/dana-lee-123"  # so it matches by address from now on
    assert (await send_settings.rep_of(db_session, rep.user_id)).sweep_matched == 1


async def test_a_name_match_needs_the_company_and_to_be_the_only_one_and_never_touches_a_prospect_with_an_address(db_session):
    rep = await rep_actor(db_session)
    one, two, other = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar")
    first, second = await _no_address(db_session, one, address=None), await _no_address(db_session, two, address=None)
    await _acme(db_session, first)
    await _acme(db_session, second)  # two Danas at Acme Payroll with open steps: ambiguous
    kept = (await _contact(db_session, other)).linkedin_url
    seen = [SweepInvite(linkedin_url="https://www.linkedin.com/in/dana-lee-123", person_name="Dana Lee", headline="at Acme Payroll"), SweepInvite(linkedin_url="https://www.linkedin.com/in/omar", person_name="Omar Lee", headline="at Elsewhere")]

    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), invites=seen), WORKING)

    assert (done.matched, done.dropped) == (0, 2)  # ambiguous, and the right name at the wrong company: a wrong person is worse than none
    assert (await _status(db_session, one.id), await _status(db_session, two.id)) == ("draft", "draft")
    assert (await db_session.get(ProspectRecord, first.id, populate_existing=True)).linkedin_url is None
    assert (await db_session.get(ProspectRecord, (await _contact(db_session, other)).id, populate_existing=True)).linkedin_url == kept


async def test_the_connections_page_confirms_the_connect_step_marks_the_prospect_connected_and_makes_the_message_due(db_session):
    from gtm.modules.linkedin_send.read_schemas import ConnectionRow, ConnectionsBody

    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    stranger = ConnectionRow(linkedin_url="https://www.linkedin.com/in/nobody", person_name="No Body", headline="somewhere", connected_label="Mon")

    done = await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), total=2, read_count=2, connections=[
        ConnectionRow(linkedin_url=contact.linkedin_url, person_name="Dana Lee", connected_label="3 days ago"), stranger]), WORKING)  # fmt: skip

    assert (done.received, done.matched, done.confirmed, done.dropped) == (2, 1, 1, 1)
    assert await _status(db_session, draft.id) == "sent" and await _confirmations(db_session) == [("connect", "connections")]
    saved = await db_session.get(ProspectRecord, contact.id, populate_existing=True)
    assert saved.linkedin_status == "accepted"  # connected, as an accepted event would
    stored = await send_settings.rep_of(db_session, rep.user_id)
    assert (stored.connections_received, stored.connections_matched, stored.connections_dropped) == (2, 1, 1)
    assert "nobody" not in " ".join((await db_session.execute(text("SELECT contacts::text FROM contacts UNION ALL SELECT activities::text FROM activities"))).scalars().all())  # the stranger isn't written anywhere


async def test_a_connections_read_sent_to_sweep_sent_with_that_source_does_the_same(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), source="connections", invites=[SweepInvite(linkedin_url=contact.linkedin_url)]), WORKING)
    assert (done.matched, done.confirmed) == (1, 1) and await _confirmations(db_session) == [("connect", "connections")]


async def test_the_backlog_clears_by_itself_for_what_matches_and_the_rest_stays_waiting_and_the_counts_say_so(db_session):
    from gtm.modules.linkedin_send import catch_up
    from gtm.modules.linkedin_send.read_schemas import ConnectionRow, ConnectionsBody

    rep = await rep_actor(db_session)
    steps = [await _approved(db_session, rep, name) for name in ("Dana", "Omar", "Eve")]  # approved before 0.3.9: waiting on the old queue
    contacts = [await _contact(db_session, step) for step in steps]
    invites = [SweepInvite(linkedin_url=contacts[0].linkedin_url), SweepInvite(linkedin_url="https://www.linkedin.com/in/x")]
    await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), total=2, read_count=2, invites=invites), WORKING)
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), connections=[ConnectionRow(linkedin_url=contacts[1].linkedin_url)]), WORKING)
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url="https://www.linkedin.com/in/stranger"), MonitorConversation(person_url=contacts[0].linkedin_url)]), WORKING)

    assert [await _status(db_session, step.id) for step in steps] == ["sent", "sent", "approved"]  # matched ones left Waiting for Watchtower; nothing was sent back
    done = await catch_up.status(db_session, rep.user_id, WORKING)
    assert (done.invitations_received, done.invitations_matched, done.invitations_dropped) == (2, 1, 1)
    assert (done.connections_received, done.connections_matched, done.connections_dropped) == (1, 1, 0)
    assert (done.conversations_received, done.conversations_matched, done.conversations_dropped) == (2, 1, 1)


async def _conversation(contact, *messages) -> MonitorBody:
    return MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=contact.linkedin_url, observed_at=WORKING.replace(hour=15).isoformat(), messages=list(messages))])


async def test_a_matched_reply_within_30_days_is_kept_with_its_text_and_stops_the_sequence_once_however_often_it_is_read(db_session):
    from gtm.modules.linkedin_send import conversation as replies_in

    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    assert replies_in.REPLY_FRESH_DAYS == 30  # one line to bring it down to 14 later
    reply = {"direction": "received", "sent_label": "Nov 1", "text": "Thanks, not now. Try me in Q2."}

    for _ in range(3):
        await watching.monitor(db_session, rep.user_id, await _conversation(contact, reply), WORKING.replace(hour=15))

    activities = await _activities(db_session, contact.id)
    assert [(words, meta["event"]) for words, meta in activities] == [("Thanks, not now. Try me in Q2.", "reply_received")]  # once, with its text
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_status == "follow_up"
    enrollment = (await db_session.execute(text("SELECT status FROM enrollments WHERE contact_id = :id"), {"id": contact.id})).scalar_one()
    assert enrollment != "active"  # the sequence stopped, as an email reply stops it


async def test_a_reply_older_than_the_window_is_only_history_and_changes_nothing(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    contact = await _contact(db_session, draft)
    old = {"direction": "received", "sent_label": "Sep 20", "text": "An old answer"}

    await watching.monitor(db_session, rep.user_id, await _conversation(contact, old), WORKING.replace(hour=15))

    assert [words for words, _ in await _activities(db_session, contact.id)] == ["An old answer"]
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_status in (None, "none")
    assert (await db_session.execute(text("SELECT status FROM enrollments WHERE contact_id = :id"), {"id": contact.id})).scalar_one() == "active"


async def test_one_alert_per_prospect_per_read_and_none_where_a_person_has_decided(db_session, monkeypatch):
    from gtm.modules.linkedin_send import events

    calls = []
    original = events._reply

    async def spy(*args, **kwargs):
        calls.append(args[1].id)
        return await original(*args, **kwargs)

    monkeypatch.setattr(events, "_reply", spy)
    rep = await rep_actor(db_session)
    live, blocked, paused = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar"), await _campaign_step(db_session, rep, "Eve")
    people = [await _contact(db_session, step) for step in (live, blocked, paused)]
    people[1].do_not_contact = True
    await db_session.execute(text("UPDATE enrollments SET status = 'paused' WHERE contact_id = :id"), {"id": people[2].id})
    three = [{"direction": "received", "sent_label": label, "text": f"Reply {label}"} for label in ("Nov 1", "Nov 2", "Nov 3")]

    for person in people:
        await watching.monitor(db_session, rep.user_id, await _conversation(person, *three), WORKING.replace(hour=15))

    assert calls == [people[0].id]  # three new replies to Dana, one handler call; nothing for the one marked do not contact or the paused campaign
    for person in people:
        assert len(await _activities(db_session, person.id)) == 3  # all kept as activities
    assert (await db_session.get(ProspectRecord, people[1].id, populate_existing=True)).linkedin_status in (None, "none")
    assert (await db_session.execute(text("SELECT status FROM enrollments WHERE contact_id = :id"), {"id": people[2].id})).scalar_one() == "paused"


async def test_what_an_unmatched_person_replied_is_dropped_before_any_write(db_session):
    rep = await rep_actor(db_session)
    await _contact(db_session, await _campaign_step(db_session, rep))
    secret = "Please don't tell anyone about the layoffs"
    stranger = MonitorConversation(person_url="https://www.linkedin.com/in/cousin", messages=[{"direction": "received", "sent_label": "Today", "text": secret}, {"direction": "sent", "sent_label": "Today", "text": secret}])

    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[stranger]), WORKING.replace(hour=15))

    assert (done.matched, done.dropped) == (0, 1)
    dumped = (await db_session.execute(text("SELECT activities::text FROM activities UNION ALL SELECT linkedin_observed_key::text FROM linkedin_observed_key"))).scalars().all()
    assert not any(secret in row or "cousin" in row for row in dumped)


async def test_a_sweep_with_list_connections_is_the_connections_read_and_list_sent_is_the_invitations(db_session):
    rep = await rep_actor(db_session)
    sent_step, connected_step = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar")
    dana, omar = await _contact(db_session, sent_step), await _contact(db_session, connected_step)

    await watching.sweep(db_session, rep.user_id, SweepBody.model_validate({"list": "sent", "read_at": WORKING.isoformat(), "invites": [{"linkedin_url": dana.linkedin_url}]}), WORKING)
    await watching.sweep(db_session, rep.user_id, SweepBody.model_validate({"list": "connections", "read_at": WORKING.isoformat(), "invites": [{"linkedin_url": omar.linkedin_url, "name": "Omar Lee", "headline": "x", "connected_label": "Mon"}]}), WORKING)

    assert await _confirmations(db_session) == [("connect", "connections"), ("connect", "sweep")] or sorted(await _confirmations(db_session)) == [("connect", "connections"), ("connect", "sweep")]
    assert (await db_session.get(ProspectRecord, omar.id, populate_existing=True)).linkedin_status == "accepted"  # connected
    assert (await db_session.get(ProspectRecord, dana.id, populate_existing=True)).linkedin_status != "accepted"  # pending only
    stored = await send_settings.rep_of(db_session, rep.user_id)
    assert (stored.sweep_received, stored.connections_received) == (1, 1)


async def test_name_is_accepted_as_well_as_person_name_on_every_row_and_on_a_conversation(db_session):
    rep = await rep_actor(db_session)
    step = await _campaign_step(db_session, rep, "Dana")
    contact = await _no_address(db_session, step, address=None)
    await _acme(db_session, contact)
    body = SweepBody.model_validate({"list": "sent", "read_at": WORKING.isoformat(), "invites": [{"linkedin_url": "https://www.linkedin.com/in/dana-lee-123", "name": "Dana Lee", "headline": "VP at Acme Payroll", "sent_days_ago": 1}]})

    done = await watching.sweep(db_session, rep.user_id, body, WORKING)

    assert (done.matched, done.confirmed) == (1, 1)
    conversation = MonitorConversation.model_validate({"person_url": "https://www.linkedin.com/in/x", "person_url_kind": "public", "person_member_url": "https://www.linkedin.com/in/ACoAAB1234567890abcdef", "name": "Dana Lee", "headline": "Acme Payroll", "thread_url": THREAD, "messages": []})
    assert conversation.person_name == "Dana Lee" and conversation.person_url_kind == "public"
    event = ObservedEvent.model_validate({"kind": "connect_pending", "linkedin_url": "https://www.linkedin.com/in/x", "name": "Dana Lee"})
    assert event.person_name == "Dana Lee"


async def test_a_member_id_is_never_a_public_address_it_is_matched_by_name_and_company_and_never_saved(db_session):
    from gtm.modules.linkedin_send.matcher import public_address

    assert public_address("https://www.linkedin.com/in/ACoAAB1234567890abcdef") is None and public_address("https://www.linkedin.com/in/dana-lee", "member_id") is None
    assert public_address("https://www.linkedin.com/in/dana-lee") == "https://www.linkedin.com/in/dana-lee"
    rep = await rep_actor(db_session)
    step = await _message_step(db_session, rep, "Dana")
    contact = await _no_address(db_session, step, address=None)
    await _acme(db_session, contact)
    member = "https://www.linkedin.com/in/ACoAAB1234567890abcdef"

    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation.model_validate({"person_url": member, "person_url_kind": "member_id", "name": "Dana Lee", "headline": "VP at Acme Payroll", "thread_url": THREAD, "new_sent": ["hi"]})]), WORKING)

    assert (done.matched, done.cleared) == (1, 1) and await _status(db_session, step.id) == "sent"  # found by name and company
    saved = await db_session.get(ProspectRecord, contact.id, populate_existing=True)
    assert saved.linkedin_url is None and saved.linkedin_thread_url == THREAD  # the member id was not saved as their address
    assert (await db_session.execute(text("SELECT address_key, kind, contact_id FROM linkedin_learned_address"))).all() == [("/in/acoaab1234567890abcdef", "member_id", contact.id)]  # learned for the rep instead
    again = MonitorConversation.model_validate({"person_url": member, "person_url_kind": "member_id", "name": "Someone Else", "headline": "x", "thread_url": THREAD})
    assert (await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[again]), WORKING)).matched == 1  # from then on it matches by that address, whatever the name


async def test_a_public_address_wins_over_a_member_id_and_replaces_a_stored_member_id_only_with_a_public_slug(db_session):
    rep = await rep_actor(db_session)
    step = await _campaign_step(db_session, rep, "Dana")
    contact = await _no_address(db_session, step, address="https://www.linkedin.com/in/ACoAAB1234567890abcdef")  # a member id was stored
    await _acme(db_session, contact)
    other = await _campaign_step(db_session, rep, "Omar")
    omar = await _contact(db_session, other)

    both = MonitorConversation.model_validate({"person_url": omar.linkedin_url, "person_url_kind": "public", "person_member_url": "https://www.linkedin.com/in/ACoAAB1234567890abcdef", "name": "Someone Else", "headline": "x"})
    assert (await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[both]), WORKING)).matched == 1  # the public address matched Omar, not the member id's name

    await watching.sweep(db_session, rep.user_id, SweepBody(read_at=WORKING.isoformat(), invites=[SweepInvite(linkedin_url="https://www.linkedin.com/in/dana-lee-123", person_name="Dana Lee", headline="VP at Acme Payroll")]), WORKING)
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_url == "https://www.linkedin.com/in/dana-lee-123"  # the stored member id was replaced by a real slug


async def test_an_accepted_event_and_the_connections_list_for_the_same_step_count_it_once_in_either_order(db_session):
    from gtm.modules.linkedin_send import events
    from gtm.modules.linkedin_send.read_schemas import ConnectionRow, ConnectionsBody
    from gtm.modules.linkedin_send.schemas import SendEvent

    rep = await rep_actor(db_session)
    first, second = await _campaign_step(db_session, rep, "Dana"), await _campaign_step(db_session, rep, "Omar")
    dana, omar = await _contact(db_session, first), await _contact(db_session, second)

    await events.take_in(db_session, rep.user_id, [SendEvent(type="accepted", linkedin_url=dana.linkedin_url, external_id="e1", at=WORKING.isoformat())], WORKING)
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), connections=[ConnectionRow(linkedin_url=dana.linkedin_url)]), WORKING)
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), connections=[ConnectionRow(linkedin_url=omar.linkedin_url)]), WORKING)
    await events.take_in(db_session, rep.user_id, [SendEvent(type="accepted", linkedin_url=omar.linkedin_url, external_id="e2", at=WORKING.isoformat())], WORKING)
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=WORKING.isoformat(), connections=[ConnectionRow(linkedin_url=omar.linkedin_url)]), WORKING)  # read again

    assert sorted(await _confirmations(db_session)) == [("connect", "connections"), ("connect", "connections")]  # one each
    for contact in (dana, omar):
        link = (await db_session.execute(text("SELECT status FROM contact_linkedin_link WHERE contact_id = :id"), {"id": contact.id})).scalar_one()
        assert link == "connected"  # it only moves forward: never back to pending
        assert len(await _activities(db_session, contact.id)) == 1  # the one touch for the confirmed step


async def test_a_mark_sent_that_was_never_opened_from_the_crm_settles_on_the_reps_word_after_48_hours_even_with_a_running_watchtower(db_session):
    """13 Nov: Watchtower had no tab to watch, so a week of waiting gains nothing."""
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "verify_mark_sent": True}
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    watchtower = await send_settings.rep_of(db_session, rep.user_id)
    watchtower.watchtower_seen_at, watchtower.watchtower_version = WORKING + timedelta(hours=47), "0.4.10"
    assert await verify.expire(db_session, WORKING + timedelta(hours=47)) == 0
    assert await verify.expire(db_session, WORKING + timedelta(hours=49)) == 1
    assert await _status(db_session, draft.id) == "sent"
