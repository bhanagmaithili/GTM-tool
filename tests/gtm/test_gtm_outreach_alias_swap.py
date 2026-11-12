"""A follow-up due takes the place of a first email to someone new when what's full is the limit a main mailbox shares across its aliases
(the gap left by "due before new", 12 Nov): the place can be on any alias of that mailbox, and never on a mailbox of its own."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.outreach import placing, sender
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_aliases import AliasGmail, alias_of, alias_rep, outreach_domains
from tests.gtm.test_gtm_outreach_sending import approved, fresh, inboxes_of, moment, new_step, reachable, reply_step, scene, tick, workspace_in_utc  # noqa: F401

ONE, OTHER = "ada@beaconli.com", "ada@beaconli.co"


@pytest.fixture
def gmail() -> AliasGmail:
    return AliasGmail()


async def _heard_from(db_session, gmail, rep, name: str, inbox):
    """Someone who has had their first email from this inbox, so what's next for them is a follow-up from it."""
    _, person_id, _ = await scene(db_session, [new_step(), reply_step()], rep=rep, first=name)
    draft = await approved(db_session, rep, person_id, moment())
    draft.chosen_inbox_id = inbox.id
    await tick(db_session, gmail, moment())
    assert (await fresh(db_session, draft)).status == "sent" and draft.outreach_inbox_id == inbox.id
    for each in await inboxes_of(db_session, rep):
        each.next_send_at = None  # the gap between two emails from one inbox doesn't matter here
    return person_id


async def _first_email(db_session, rep, name: str, inbox, when):
    """A first email to someone new, with the From the rep chose on its card."""
    _, person_id, _ = await scene(db_session, first=name, rep=rep)
    draft = await approved(db_session, rep, person_id, when)
    draft.chosen_inbox_id = inbox.id
    return draft


async def _mailbox_day(db_session, rep, *, left: int) -> None:
    """The main mailbox has this many places left today across its aliases. Each alias has plenty of its own."""
    used = 0
    for inbox in await inboxes_of(db_session, rep):
        inbox.counted_on, inbox.next_send_at = moment().date(), None
        used += inbox.sent_today if inbox.kind == "alias" else 0
    await outreach_domains(db_session, rep, alias_mailbox_cap=used + left)


async def _plan(db_session, hour: int, *drafts) -> None:
    await sender.plan(db_session, moment(hour=hour))
    await db_session.flush()
    for draft in drafts:
        await fresh(db_session, draft)


async def _due_tomorrow(db_session, draft) -> None:
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE id = (SELECT run_id FROM outreach_draft WHERE id = :d)"), {"due": moment(days=1, hour=10), "d": draft.id})


async def test_a_follow_up_due_on_one_alias_takes_the_place_of_a_first_email_on_another_alias_of_the_same_mailbox(db_session, gmail):
    """Before, the alias had room of its own but the mailbox's shared limit was used up by the other alias's first emails, so the follow-up waited while they went."""
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    old = await _heard_from(db_session, gmail, rep, "Old", one)
    first_email = await _first_email(db_session, rep, "Sam", other, moment(hour=7))
    await _mailbox_day(db_session, rep, left=1)
    await _plan(db_session, 8, first_email)
    assert first_email.status == "scheduled" and first_email.outreach_inbox_id == other.id  # it took the mailbox's one place left
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _plan(db_session, 9, followup, first_email)
    assert followup.status == "scheduled" and followup.outreach_inbox_id == one.id and followup.scheduled_for.date() == moment().date()
    assert first_email.status == "approved" and first_email.capacity_wait and first_email.send_note == placing.FULL
    assert first_email.scheduled_for.date() == moment(days=1).date()  # back to waiting for its inbox, with the time it'll go by itself


async def test_a_follow_up_not_due_until_tomorrow_leaves_the_other_alias_first_email_where_it_is(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    old = await _heard_from(db_session, gmail, rep, "Old", one)
    first_email = await _first_email(db_session, rep, "Sam", other, moment(hour=7))
    await _mailbox_day(db_session, rep, left=1)
    await _plan(db_session, 8, first_email)
    placed_for = first_email.scheduled_for
    assert first_email.status == "scheduled"
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _due_tomorrow(db_session, followup)
    await _plan(db_session, 9, followup, first_email)
    assert first_email.status == "scheduled" and first_email.outreach_inbox_id == other.id and first_email.scheduled_for == placed_for  # nobody's place is taken for nothing
    assert followup.status == "approved" and followup.capacity_wait and followup.scheduled_for.date() == moment(days=1).date()


async def test_a_follow_up_due_never_takes_the_place_of_another_follow_up_on_the_other_alias(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    old, earlier = await _heard_from(db_session, gmail, rep, "Old", one), await _heard_from(db_session, gmail, rep, "Earlier", other)
    await _mailbox_day(db_session, rep, left=1)
    placed = await approved(db_session, rep, earlier, moment(hour=7), subject=None)
    await _plan(db_session, 8, placed)
    placed_for = placed.scheduled_for
    assert placed.status == "scheduled" and placed.outreach_inbox_id == other.id
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _plan(db_session, 9, followup, placed)
    assert placed.status == "scheduled" and placed.scheduled_for == placed_for
    assert followup.status == "approved" and followup.capacity_wait and followup.send_note == placing.FULL


async def test_a_first_email_on_the_reps_own_mailbox_is_never_moved_for_a_follow_up_on_an_alias(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    own = await make_inbox(db_session, rep, "ada@trybeacon.co")
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    old = await _heard_from(db_session, gmail, rep, "Old", one)
    await _mailbox_day(db_session, rep, left=0)  # the aliases' shared day is used up; the rep's own mailbox has room
    first_email = await _first_email(db_session, rep, "Sam", own, moment(hour=7))
    await _plan(db_session, 8, first_email)
    placed_for = first_email.scheduled_for
    assert first_email.status == "scheduled" and first_email.outreach_inbox_id == own.id
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _plan(db_session, 9, followup, first_email)
    assert first_email.status == "scheduled" and first_email.outreach_inbox_id == own.id and first_email.scheduled_for == placed_for
    assert followup.status == "approved" and followup.capacity_wait and followup.send_note == placing.FULL
    # And it's never even tried: only the alias itself and the other alias of its main mailbox are looked at.
    everyone = {inbox.id: inbox for inbox in await inboxes_of(db_session, rep)}
    on_each = {inbox_id: [(moment(), first_email, None, None, inbox)] for inbox_id, inbox in everyone.items()}
    assert {item[4].id for item in placing.places_to_take(on_each, one, everyone)} == {one.id, other.id}
    assert {item[4].id for item in placing.places_to_take(on_each, own, everyone)} == {own.id}


async def test_another_reps_alias_is_never_looked_at(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    someone = await make_inbox(db_session, await rep_actor(db_session, inboxes=0), "bo@beaconli.com")
    someone.kind, someone.send_via_mailbox_id = "alias", one.send_via_mailbox_id  # not something the CRM sets up, but if it ever were
    first_email = await _first_email(db_session, rep, "Sam", other, moment(hour=7))
    everyone = {inbox.id: inbox for inbox in (one, other, someone)}
    on_each = {inbox_id: [(moment(), first_email, None, None, inbox)] for inbox_id, inbox in everyone.items() if inbox_id != one.id}
    assert [item[4].id for item in placing.places_to_take(on_each, one, everyone)] == [other.id]


async def test_with_two_first_emails_on_the_mailbox_the_one_approved_last_gives_way_whatever_order_the_database_gives(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE, OTHER))
    one, other = await alias_of(db_session, rep, ONE), await alias_of(db_session, rep, OTHER)
    old = await _heard_from(db_session, gmail, rep, "Old", one)
    sooner = await _first_email(db_session, rep, "Sam", other, moment(hour=7))
    later = await _first_email(db_session, rep, "Kim", one, moment(hour=7) + timedelta(minutes=30))
    await _mailbox_day(db_session, rep, left=2)
    await _plan(db_session, 8, sooner, later)
    assert sooner.status == "scheduled" and later.status == "scheduled" and sooner.scheduled_for == later.scheduled_for  # both late by 9, so only when each was approved tells them apart
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _plan(db_session, 9, followup, sooner, later)
    assert followup.status == "scheduled" and followup.outreach_inbox_id == one.id
    assert sooner.status == "scheduled" and sooner.outreach_inbox_id == other.id
    assert later.status == "approved" and later.capacity_wait and later.send_note == placing.FULL


async def test_a_lone_alias_swaps_on_itself_as_any_single_inbox_does(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(ONE,))
    one = await alias_of(db_session, rep, ONE)
    old = await _heard_from(db_session, gmail, rep, "Old", one)
    first_email = await _first_email(db_session, rep, "Sam", one, moment(hour=7))
    await _mailbox_day(db_session, rep, left=1)
    await _plan(db_session, 8, first_email)
    assert first_email.status == "scheduled"
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await _plan(db_session, 9, followup, first_email)
    assert followup.status == "scheduled" and followup.outreach_inbox_id == one.id
    assert first_email.status == "approved" and first_email.capacity_wait and first_email.send_note == placing.FULL
