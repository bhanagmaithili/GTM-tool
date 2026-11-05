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
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.asyncio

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
