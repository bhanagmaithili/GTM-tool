"""A Messaging row with no public address (a member id) is matched by name to the one person in the rep's open queue (Rakesh, 13 Nov 2026): no company needed."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import watching
from gtm.modules.linkedin_send.names import looks_like_group
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation, MonitorMessage
from gtm.modules.outreach import fit_hold
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import _contact, _message_step, _status

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
MEMBER = "https://www.linkedin.com/in/ACoAAxxxxxxxxxxxxxx"


def _now():
    return utc_now_naive() + timedelta(hours=1)


def _row(name, now, *, label="Today", url=MEMBER, kind="member_id", sent=True, **more):
    messages = [MonitorMessage(direction="sent", sent_label=label, text="Hi")] if sent else []
    return MonitorBody(conversations=[MonitorConversation(person_url=url, person_url_kind=kind, person_name=name, observed_at=now.isoformat(), messages=messages, **more)])


async def _verdicts(session):
    return (await session.execute(text("SELECT verdict, verdict_detail FROM linkedin_intake_log ORDER BY received_at"))).all()


async def _suggested(session) -> int:
    return await session.scalar(text("SELECT count(*) FROM linkedin_suggestion WHERE status = 'pending'"))


async def test_a_unique_name_with_a_message_sent_since_the_step_settles_it_without_connecting_them(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    result = await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now), now)
    assert (result.matched, result.cleared) == (1, 1) and await _status(db_session, draft.id) == "sent"
    assert ("matched", "by_name_queue") in await _verdicts(db_session)
    assert await _suggested(db_session) == 0  # find()'s own "is this them?" for the same exact name is withdrawn
    assert await db_session.scalar(text("SELECT count(*) FROM contact_linkedin_link WHERE contact_id = :c AND status IN ('connected','replied')"), {"c": contact.id}) == 0


async def test_a_message_from_before_the_step_does_not_settle_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now, label="3 days ago"), now)).cleared == 0
    assert (await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now, sent=False), now)).cleared == 0
    assert await _status(db_session, draft.id) == "draft"


async def test_new_sent_text_after_the_step_settles_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    now = _now()
    body = _row("Dana Lee", now, sent=False, new_sent=["Hello"])
    assert (await watching.monitor(db_session, rep.user_id, body, now)).cleared == 1 and await _status(db_session, draft.id) == "sent"


@pytest.mark.parametrize("name", ["DANA LEE", "Dána Léé", "Dr. Dana Lee, PhD", "Dana Lee (she/her) 🚀", "Dana Q. Lee MBA", "dana   lee,  MBA, PMP"])
async def test_the_usual_name_variants_match(db_session, name):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _row(name, now), now)).cleared == 1
    assert await _status(db_session, draft.id) == "sent"


@pytest.mark.parametrize("name", ["Dana Smith", "Dan Lee", "Dana", "Dana Lee, Omar Khan", "Dana Lee and Omar Khan", "Dana Lee and 2 others"])
async def test_another_name_or_a_group_does_not_match(db_session, name):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _row(name, now), now)).cleared == 0
    assert await _status(db_session, draft.id) == "draft"


def test_what_looks_like_a_group():
    assert looks_like_group("Dana Lee, Omar Khan") and looks_like_group("Dana Lee & Omar Khan") and looks_like_group("Dana Lee and 2 others")
    assert not looks_like_group("Dana Lee, PhD") and not looks_like_group("Dana Lee MBA") and not looks_like_group("Dana Lee")


async def test_two_people_with_the_name_in_the_reps_queue_are_not_settled_and_become_suggestions(db_session):
    rep = await rep_actor(db_session)
    one, two = await _message_step(db_session, rep, "Dana"), await _message_step(db_session, rep, "Dana")
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now), now)).cleared == 0
    assert (await _status(db_session, one.id), await _status(db_session, two.id)) == ("draft", "draft")
    assert await _suggested(db_session) == 2


async def test_another_reps_queue_does_not_count(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    mine, theirs = await _message_step(db_session, rep, "Dana"), await _message_step(db_session, other, "Dana")
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now), now)).cleared == 1  # not ambiguous: the other rep's Dana is not in this queue
    assert (await _status(db_session, mine.id), await _status(db_session, theirs.id)) == ("sent", "draft")
    third = await rep_actor(db_session)
    assert (await watching.monitor(db_session, third.user_id, _row("Dana Lee", now), now)).cleared == 0  # a rep with no such step: nothing


async def test_a_held_step_is_refused(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    (await _contact(db_session, draft)).prospect_status = fit_hold.REJECTED
    await db_session.flush()
    now = _now()
    result = await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now), now)
    assert (result.matched, result.cleared) == (0, 0) and await _status(db_session, draft.id) != "sent"


async def test_an_answered_no_for_the_row_decides(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    now = _now()
    await db_session.execute(text("INSERT INTO linkedin_suggestion (id, rep_user_id, contact_id, address_key, kind, first_seen_at, status) VALUES (gen_random_uuid(), :r, :c, '/in/acoaaxxxxxxxxxxxxxx', 'message', now(), 'no')"), {"r": rep.user_id, "c": draft.contact_id})
    assert (await watching.monitor(db_session, rep.user_id, _row("Dana Lee", now), now)).cleared == 0
    assert await _status(db_session, draft.id) == "draft"


async def test_a_row_with_a_public_address_takes_the_normal_path(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    await watching.monitor(db_session, rep.user_id, _row("Someone Else", now, url=contact.linkedin_url, kind="public"), now)
    assert ("matched", "address") in await _verdicts(db_session) and not any(detail == "by_name_queue" for _, detail in await _verdicts(db_session))


async def test_an_open_suggestion_from_an_earlier_read_does_not_block_a_list_row_with_the_reps_own_message(db_session):
    """13 Nov, Charlie Guiguet: an earlier thread read of the same member id left a pending suggestion; the later list row (name, 'You:' preview, day label) must still settle by name."""
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    name = f"{contact.first_name} {contact.last_name}"
    first = MonitorBody(conversations=[MonitorConversation(person_url=MEMBER, person_url_kind="member_id", person_name=name, observed_at=now.isoformat(), messages=[], new_sent=[], source="thread")])
    await watching.monitor(db_session, rep.user_id, first, now)  # no evidence of a message: no settle, find() may leave a suggestion for this id
    assert await _status(db_session, draft.id) != "sent"
    row = MonitorConversation(person_url=MEMBER, person_url_kind="member_id", person_name=name, observed_at=now.isoformat(), messages=[], new_sent=["(sent)"], source="inbox_list", day_label="Today")
    done = await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[row]), now)
    assert done.cleared == 1 and await _status(db_session, draft.id) == "sent"
    assert (await _verdicts(db_session))[-1] == ("matched", "by_name_queue")


async def _named_step(session, rep, first, last):
    draft = await _message_step(session, rep, first)
    contact = await _contact(session, draft)
    contact.first_name, contact.last_name = first, last
    await session.flush()
    return draft, contact


async def test_a_crm_surname_that_is_one_letter_matches_the_linkedin_surname_that_starts_with_it(db_session):
    """13 Nov (Rakesh): 'Jesse T.' in the CRM, 'Jesse Thomas, MBA' on LinkedIn; Jesse Tripp is not in her queue."""
    rep = await rep_actor(db_session)
    draft, _ = await _named_step(db_session, rep, "Jesse", "T.")
    now = _now()
    done = await watching.monitor(db_session, rep.user_id, _row("Jesse Thomas, MBA", now), now)
    assert done.cleared == 1 and await _status(db_session, draft.id) == "sent"
    assert (await _verdicts(db_session))[-1] == ("matched", "by_name_queue")


async def test_an_initial_does_not_match_a_surname_with_another_letter_or_another_first_name(db_session):
    rep = await rep_actor(db_session)
    draft, _ = await _named_step(db_session, rep, "Jesse", "T.")
    now = _now()
    for other in ("Jesse Roberts", "Jessie Thomas"):
        assert (await watching.monitor(db_session, rep.user_id, _row(other, now), now)).cleared == 0
    assert await _status(db_session, draft.id) != "sent"


async def test_two_people_who_fit_the_same_initial_are_a_suggestion_never_settled(db_session):
    rep = await rep_actor(db_session)
    first, _ = await _named_step(db_session, rep, "Jesse", "T.")
    second, _ = await _named_step(db_session, rep, "Jesse", "Thomas")  # a full-name Jesse Thomas also in the queue: two candidates
    now = _now()
    done = await watching.monitor(db_session, rep.user_id, _row("Jesse Thomas", now), now)
    assert done.cleared == 0 and await _suggested(db_session) == 2
    assert await _status(db_session, first.id) != "sent" and await _status(db_session, second.id) != "sent"
