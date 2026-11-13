"""What Watchtower's reads showed is kept per matched prospect, and a step they prove sent is marked sent, however late the step came (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import seen, watching
from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.linkedin_send.read_schemas import ConnectionRow, ConnectionsBody, MonitorBody, MonitorConversation, SweepBody, SweepInvite
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _contact, _message_step, _status

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]


def _now():
    return utc_now_naive() + timedelta(hours=1)


async def _read(session, rep, contact, days_ago, now):
    """A Sent invitations read that has the person on it but no step open yet to confirm (the step is made afterwards, as when it was approved later)."""
    await watching.sweep(session, rep.user_id, SweepBody(read_at=now.isoformat(), total=1, read_count=1, source="rep_page", invites=[SweepInvite(linkedin_url=contact.linkedin_url, sent_days_ago=days_ago)]), now)


async def test_a_read_is_kept_for_a_prospect_and_a_step_sent_by_hand_after_it_was_made_is_marked_sent_from_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    # The invitation went out today, after the step was made; the read arrives when the step is parked (held), so the post itself did not settle it.
    draft.status = "held"
    await db_session.flush()
    await _read(db_session, rep, contact, 0, now)
    assert await _status(db_session, draft.id) == "sent"  # open (held) steps are matched at the read as before
    [row] = (await db_session.scalars(select(LinkedInSeenRecord))).all()
    assert (row.rep_user_id, row.contact_id, row.kind, row.source) == (rep.user_id, contact.id, "invite", "sweep")


async def test_a_step_created_after_the_read_is_matched_by_the_reconcile_when_the_invitation_is_on_or_after_the_day_it_was_made(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"  # nothing open when the read comes
    await db_session.flush()
    await _read(db_session, rep, contact, 0, now)
    draft.status = "approved"  # the step is approved afterwards
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1
    fresh = await db_session.get(type(draft), draft.id, populate_existing=True)
    assert fresh.status == "sent" and fresh.linkedin_confirmed_at is not None
    assert (await db_session.execute(text("SELECT kind, source FROM linkedin_confirmation"))).all() == [("connect", "sweep")]
    assert await seen.reconcile(db_session, now) == 0


async def test_an_invitation_from_before_the_step_was_made_marks_it_dated_the_invitations_day_and_is_counted_once(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await _read(db_session, rep, contact, 5, now)  # sent 5 days ago by hand: the read itself logs that touch (no step open to confirm)
    draft.status = "approved"
    await db_session.flush()
    before = (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact.id})).scalar()
    assert before == 1 and await seen.reconcile(db_session, now) == 1
    fresh = await db_session.get(type(draft), draft.id, populate_existing=True)
    assert fresh.status == "sent" and fresh.linkedin_confirmed_at is not None
    assert (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact.id})).scalar() == 1  # the step is done from the touch on file, nothing counted twice


async def test_an_older_invitation_with_no_touch_on_file_is_marked_and_counted_on_its_day(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await _read(db_session, rep, contact, 20, now)  # older than the 14 days a read back-dates a touch for: nothing on file
    draft.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1
    fresh = await db_session.get(type(draft), draft.id, populate_existing=True)
    assert fresh.status == "sent" and fresh.sent_at.date() == (now - timedelta(days=20)).date()


async def test_a_connection_read_is_kept_too_and_a_step_held_for_not_a_fit_is_never_marked(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=now.isoformat(), total=1, read_count=1, source="rep_page", connections=[ConnectionRow(linkedin_url=contact.linkedin_url, connected_label="today")]), now)
    assert [(row.kind, row.event_on) for row in (await db_session.scalars(select(LinkedInSeenRecord))).all()] == [("connected", now.date())]
    draft.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1 and await _status(db_session, draft.id) == "sent"


async def test_only_prospects_are_kept_never_someone_elses_connection(db_session):
    rep = await rep_actor(db_session)
    now = _now()
    await watching.sweep(db_session, rep.user_id, SweepBody(read_at=now.isoformat(), total=2, read_count=2, source="rep_page", invites=[SweepInvite(linkedin_url="https://www.linkedin.com/in/not-a-prospect", sent_days_ago=1)]), now)
    assert (await db_session.scalars(select(LinkedInSeenRecord))).all() == []


async def test_a_member_id_conversation_with_an_own_persons_exact_name_becomes_a_suggestion_and_the_reps_yes_settles_it(db_session):
    from sqlalchemy import select as _select

    from gtm.modules.linkedin_send import suggestions
    from gtm.modules.linkedin_send.models_match import LinkedInSuggestionRecord

    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    name = f"{contact.first_name} {contact.last_name}"
    now = _now()
    member = dict(person_url="https://www.linkedin.com/in/ACoAABcdefghijklmnop", person_url_kind="member_id", person_name=name, observed_at=now.isoformat())
    first = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(**member)]), now)
    assert (first.matched, first.cleared) == (0, 0) and await _status(db_session, draft.id) == "draft"  # a name with no message sent since the step never settles it (with one it does: test_gtm_linkedin_by_name_queue.py)
    [suggestion] = (await db_session.scalars(_select(LinkedInSuggestionRecord))).all()
    assert (suggestion.contact_id, suggestion.status) == (contact.id, "pending")
    await suggestions.answer(db_session, rep.user_id, suggestion.id, "yes", now)  # the rep's answer teaches the CRM the address
    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(**member, new_sent=["Thanks again"])]), now)
    assert (done.matched, done.cleared) == (1, 1) and await _status(db_session, draft.id) == "sent"


async def test_two_people_with_the_same_name_or_a_message_from_before_the_step_do_not_match(db_session):
    rep = await rep_actor(db_session)
    first = await _message_step(db_session, rep, "Dana")
    twin = await _message_step(db_session, rep, "Dana")
    names = {f"{(await _contact(db_session, one)).first_name} {(await _contact(db_session, one)).last_name}" for one in (first, twin)}
    for one in (twin,):
        contact = await _contact(db_session, one)
        contact.first_name, contact.last_name = (await _contact(db_session, first)).first_name, (await _contact(db_session, first)).last_name
    await db_session.flush()
    name = next(iter(names)) if len(names) == 1 else f"{(await _contact(db_session, first)).first_name} {(await _contact(db_session, first)).last_name}"
    now = _now()
    ambiguous = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url="https://www.linkedin.com/in/ACoAAxxxxxxxxxxxxxx", person_url_kind="member_id", person_name=name, new_sent=["hi"], observed_at=now.isoformat())]), now)
    assert ambiguous.matched == 0
    early = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url="https://www.linkedin.com/in/ACoAAyyyyyyyyyyyyyy", person_url_kind="member_id", person_name="Someone Else", new_sent=["hi"], observed_at=(now - timedelta(days=3)).isoformat())]), now)
    assert early.matched == 0


async def test_the_labels_as_the_extension_reads_them_give_a_day():
    from datetime import date, datetime

    from gtm.modules.linkedin_send import labels

    read = datetime(2026, 11, 12, 10, 0)
    assert labels.day_of("Connected 2 weeks ago", read) == date(2026, 10, 29) and labels.day_of("Connected on Oct 3, 2026", read) == date(2026, 10, 3)
    assert labels.day_of("Sent 3 days ago", read) == date(2026, 11, 9) and labels.day_of("3 days ago", read) == date(2026, 11, 9)


async def test_one_invitation_marks_only_the_earliest_connect_step_for_a_person_in_two_campaigns(db_session):
    rep = await rep_actor(db_session)
    first = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, first)
    second = await _campaign_step(db_session, rep, "Dana2")
    second.contact_id = contact.id  # the same person in another campaign of the same rep
    now = _now()
    first.status = second.status = "discarded"
    await db_session.flush()
    await _read(db_session, rep, contact, 0, now)
    first.status = second.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1
    assert sorted([await _status(db_session, first.id), await _status(db_session, second.id)]) == ["approved", "sent"]


async def test_a_pending_invitation_with_no_readable_label_settles_the_step_from_the_day_it_was_first_seen(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await watching.sweep(db_session, rep.user_id, SweepBody(read_at=now.isoformat(), total=1, read_count=1, source="rep_page", invites=[SweepInvite(linkedin_url=contact.linkedin_url, sent_days_ago=None)]), now)
    [row] = (await db_session.scalars(select(LinkedInSeenRecord))).all()
    assert row.event_on is None
    draft.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1 and await _status(db_session, draft.id) == "sent"


async def test_a_connection_the_rep_never_asked_for_marks_the_step_done_and_counts_no_connect(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await watching.connections(db_session, rep.user_id, ConnectionsBody(read_at=now.isoformat(), total=1, read_count=1, source="rep_page", connections=[ConnectionRow(linkedin_url=contact.linkedin_url, connected_label="Connected 3 days ago")]), now)
    draft.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1 and await _status(db_session, draft.id) == "sent"
    assert (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact.id})).scalar() == 0  # done, nothing counted for the rep


async def test_a_conversation_with_a_prospect_means_connected_and_settles_the_connect_step_without_a_count(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    draft.status = "discarded"
    await db_session.flush()
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url=contact.linkedin_url, person_url_kind="public", person_name="Dana", new_sent=["hi"], observed_at=now.isoformat())]), now)
    draft.status = "approved"
    await db_session.flush()
    assert await seen.reconcile(db_session, now) == 1 and await _status(db_session, draft.id) == "sent"


async def test_the_minute_pass_never_raises_so_the_rest_of_the_tick_goes_on(db_session, monkeypatch):
    async def boom(session, now):
        raise RuntimeError("one bad row")

    monkeypatch.setattr(seen, "reconcile", boom)
    assert await seen.sweep(db_session, _now()) == 0


async def test_every_read_answers_with_how_many_of_the_reps_steps_still_wait_and_a_connections_read_through_sweep_sent_keeps_its_labels(db_session):
    rep = await rep_actor(db_session)
    waiting = await _campaign_step(db_session, rep, "Dana")
    waiting.status = "approved"
    other = await _campaign_step(db_session, rep, "Omar")
    contact = await _contact(db_session, other)
    now = _now()
    await db_session.flush()
    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=now.isoformat(), total=1, read_count=1, source="connections", invites=[SweepInvite(linkedin_url=contact.linkedin_url, connected_label="Connected 3 days ago")]), now)
    assert (done.received, done.matched, done.confirmed) == (1, 1, 1)
    assert done.waiting_now is not None and (done.waiting_now.connect, done.waiting_now.message) == (1, 0)  # Dana's approved connect step still waits; Omar's was settled
    [row] = (await db_session.scalars(select(LinkedInSeenRecord))).all()
    assert (row.kind, row.event_on) == ("connected", (now - timedelta(days=3)).date())  # the label made it through /sweep-sent
    monitor = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[]), now)
    assert monitor.waiting_now is not None and monitor.waiting_now.connect == 1


async def test_a_name_alone_never_matches_a_row_the_rep_has_a_suggestion_for_or_said_no_to_and_never_marks_connected(db_session):
    from gtm.modules.linkedin_send import suggestions
    from gtm.modules.watchtower.matching import person_key

    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    name = f"{contact.first_name} {contact.last_name}"
    now = _now()
    url = "https://www.linkedin.com/in/ACoAABcdefghijklmnop"
    key = person_key(url)
    row = dict(person_url=url, person_url_kind="member_id", person_name=name, new_sent=["hi"], observed_at=now.isoformat())

    # (a) a suggestion is open for that row: the name fallback does not run
    await suggestions.suggest(db_session, rep.user_id, contact.id, key, "message", now.date(), now)
    open_one = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(**row)]), now)
    assert (open_one.matched, open_one.cleared) == (0, 0) and await _status(db_session, draft.id) == "draft"
    # (a) answered No: still not, on every later read
    await db_session.execute(text("UPDATE linkedin_suggestion SET status = 'no' WHERE rep_user_id = :r"), {"r": rep.user_id})
    dismissed = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(**row)]), now)
    assert (dismissed.matched, dismissed.cleared) == (0, 0) and await _status(db_session, draft.id) == "draft"

    # (b) a different person, no suggestion yet: a message sent since their step settles it by name (13 Nov), without saying they are connected
    other = await _message_step(db_session, rep, "Omar")
    contact2 = await _contact(db_session, other)
    fresh = dict(person_url="https://www.linkedin.com/in/ACoAAzzzzzzzzzzzzzzz", person_url_kind="member_id", person_name=f"{contact2.first_name} {contact2.last_name}", new_sent=["hi"], observed_at=now.isoformat())
    nothing = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(**fresh)]), now)
    assert (nothing.matched, nothing.cleared) == (1, 1) and await _status(db_session, other.id) == "sent"
    assert [row.contact_id for row in (await db_session.scalars(select(LinkedInSeenRecord))).all() if row.kind == "connected"] == []


async def test_a_read_of_the_address_of_one_of_the_reps_own_people_matches_even_when_their_account_is_gone(db_session):
    from gtm.modules.accounts.models import AccountRecord

    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    account = await db_session.get(AccountRecord, contact.company_id)
    account.deleted_at = utc_now_naive()  # the live-company lookup no longer sees them
    await db_session.flush()
    now = _now()
    done = await watching.sweep(db_session, rep.user_id, SweepBody(read_at=now.isoformat(), total=1, read_count=1, source="rep_page", invites=[SweepInvite(linkedin_url=contact.linkedin_url + "/?miniProfileUrn=x", sent_days_ago=0)]), now)
    assert done.matched == 1  # recognised (nothing is sent to people of a gone account, so the step itself is not marked)
    assert [(row.contact_id, row.kind) for row in (await db_session.scalars(select(LinkedInSeenRecord))).all()] == [(contact.id, "invite")]
