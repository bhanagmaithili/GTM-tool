"""R20 delta (Rakesh, 14 Nov 2026): what a by-name match wrote is HELD for the rep's answer to "Is this them?": Yes stores it, No discards it, an unanswered question expires."""
from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import events, held_text, suggestions, watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation
from gtm.modules.outreach import replies
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import THREAD, _activities, _contact, _no_address

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
SECRET = "Held words 9917: call me about the Q3 budget"
SEEN = WORKING.replace(hour=15)
MEMBER = "https://www.linkedin.com/in/ACoAAzzzzzzzzzzzzzzz"


def _read(*messages, seen=SEEN, name="Dana Lee", headline="Consultant at Elsewhere Ltd") -> MonitorBody:
    return MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=MEMBER, person_url_kind="member_id", person_name=name, headline=headline, observed_at=seen.isoformat(), messages=list(messages))])


def _them(words=SECRET, label="Today"):
    return {"direction": "received", "sent_label": label, "text": words}


async def _setup(session):
    rep = await rep_actor(session)
    step = await _campaign_step(session, rep, "Dana")
    contact = await _no_address(session, step, address=None)  # no address, no company in the headline: only a question for the rep
    return rep, contact


async def _held(session) -> list[tuple[str, str]]:
    return list((await session.execute(text("SELECT label, text FROM linkedin_held_message ORDER BY created_at, label, text"))).all())


async def _suggestion_id(session):
    return (await session.execute(text("SELECT id FROM linkedin_suggestion WHERE status = 'pending'"))).scalar_one()


async def _tables_holding(session, needle: str) -> list[str]:
    """Every table of the database whose rows contain the text."""
    names = (await session.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"))).scalars().all()
    return [name for name in names if await session.scalar(text(f'SELECT EXISTS (SELECT 1 FROM "{name}" AS t WHERE t::text LIKE :needle)'), {"needle": f"%{needle}%"})]


async def test_a_name_only_conversation_with_an_open_question_holds_what_they_wrote_for_that_rep_only(db_session, monkeypatch):
    # The card is read "now"; held words expire 14 days after they were seen, and SEEN is a fixed date, so the card reads at SEEN (else this fails from 17 Nov 2026 on).
    monkeypatch.setattr(suggestions, "utc_now_naive", lambda: SEEN)
    rep, contact = await _setup(db_session)
    other = await rep_actor(db_session)

    done = await watching.monitor(db_session, rep.user_id, _read(_them(), {"direction": "sent", "sent_label": "Today", "text": "my own words"}), SEEN)

    assert (done.matched, done.dropped) == (0, 1)
    assert await _held(db_session) == [("Today", SECRET)]  # received only, the rep's own words are not held
    card = (await suggestions.pending(db_session, rep.user_id)).items
    assert [(line.label, line.text) for line in card[0].held] == [("Today", SECRET)]
    assert (await suggestions.pending(db_session, other.user_id)).items == []  # the rep's own card only
    assert await _activities(db_session, contact.id) == []


async def test_before_yes_the_text_is_in_no_activity_no_intake_row_no_notification_and_never_reaches_the_reply_agent(db_session, monkeypatch, caplog):
    rep, contact = await _setup(db_session)
    caplog.set_level(logging.DEBUG)
    calls = []

    async def spy(*args, **kwargs):
        calls.append(args)
        return False

    monkeypatch.setattr(replies, "received_on_linkedin", spy)
    monkeypatch.setattr(events, "_reply", spy)

    for _ in range(2):
        await watching.monitor(db_session, rep.user_id, _read(_them()), SEEN)

    assert await _held(db_session) == [("Today", SECRET)]  # twice read, held once
    assert not any(SECRET in (words or "") for words, _ in await _activities(db_session, contact.id))  # 1. activities / the timeline
    intake = (await db_session.execute(text("SELECT payload::text, verdict_detail FROM linkedin_intake_log"))).all()
    assert intake and not any("Held words" in str(value) for row in intake for value in row)  # 2. the intake log (counts only)
    assert calls == []  # 3. the reply agent and the reply consequences never ran
    assert await _tables_holding(db_session, "Held words 9917") == ["linkedin_held_message"]  # 4. nowhere else: no notification, task, studio run, log row
    assert "Held words" not in caplog.text and "9917" not in caplog.text


async def test_yes_turns_the_held_lines_into_the_prospects_replies_once_runs_the_consequences_once_and_deletes_them(db_session, monkeypatch):
    rep, contact = await _setup(db_session)
    await watching.monitor(db_session, rep.user_id, _read(_them("Older line", "Nov 1"), _them()), SEEN)
    calls = []
    original = events._reply

    async def spy(*args, **kwargs):
        calls.append(args[1].id)
        return await original(*args, **kwargs)

    monkeypatch.setattr(events, "_reply", spy)

    await suggestions.answer(db_session, rep.user_id, await _suggestion_id(db_session), "yes", SEEN)

    kept = [(words, meta["via"], meta["event"]) for words, meta in await _activities(db_session, contact.id)]
    assert sorted(kept) == [("Held words 9917: call me about the Q3 budget", "watchtower-monitor", "reply_received"), ("Older line", "watchtower-monitor", "reply_received")]
    assert calls == [contact.id]  # once, for the newest
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_status == "follow_up"
    assert await _held(db_session) == []
    await watching.monitor(db_session, rep.user_id, _read(_them(), headline=None), SEEN)  # the address is theirs now: the same reply is not added again
    assert len(await _activities(db_session, contact.id)) == 2


async def test_no_deletes_the_held_lines_at_once_and_nothing_is_stored(db_session):
    rep, contact = await _setup(db_session)
    await watching.monitor(db_session, rep.user_id, _read(_them()), SEEN)

    await suggestions.answer(db_session, rep.user_id, await _suggestion_id(db_session), "no", SEEN)

    assert await _held(db_session) == [] and await _activities(db_session, contact.id) == []
    assert await _tables_holding(db_session, "Held words 9917") == []
    await watching.monitor(db_session, rep.user_id, _read(_them()), SEEN)  # answered No: not asked again, nothing held
    assert await _held(db_session) == []


async def test_a_question_that_ends_any_other_way_deletes_its_held_lines(db_session):
    rep, _ = await _setup(db_session)
    await watching.monitor(db_session, rep.user_id, _read(_them()), SEEN)
    assert len(await _held(db_session)) == 1

    await db_session.execute(text("DELETE FROM linkedin_suggestion"))  # superseded or withdrawn (the by-name rule deletes it): the foreign key cascades

    assert await _held(db_session) == []


async def test_at_most_10_lines_are_held_per_question_and_a_group_chat_holds_nothing(db_session):
    rep, _ = await _setup(db_session)
    many = [_them(f"line {n}") for n in range(13)]

    await watching.monitor(db_session, rep.user_id, _read(*many), SEEN)
    await watching.monitor(db_session, rep.user_id, _read(*many), SEEN)
    assert len(await _held(db_session)) == 10

    other, _ = await _setup(db_session)
    await watching.monitor(db_session, other.user_id, _read(_them(), name="Dana Lee, Sam Other"), SEEN)
    assert await db_session.scalar(text("SELECT count(*) FROM linkedin_held_message WHERE rep_user_id = :r"), {"r": other.user_id}) == 0


async def test_an_unanswered_question_expires_14_days_after_the_last_line_never_past_21_days_from_opening_and_the_sweep_clears_it(db_session):
    rep, _ = await _setup(db_session)
    start = utc_now_naive()  # a question is opened at the real clock
    await watching.monitor(db_session, rep.user_id, _read(_them(), seen=start), start)
    opened = (await db_session.execute(text("SELECT first_seen_at FROM linkedin_suggestion"))).scalar_one()
    expires = (await db_session.execute(text("SELECT expires_at FROM linkedin_held_message"))).scalar_one()
    assert expires - start == timedelta(days=14)

    later = start + timedelta(days=10)
    await watching.monitor(db_session, rep.user_id, _read(_them("another line"), seen=later), later)  # a new line extends it, but never past 21 days from opening
    assert {row for row in (await db_session.execute(text("SELECT expires_at FROM linkedin_held_message"))).scalars()} == {opened + timedelta(days=21)}

    assert await held_text.sweep(db_session, opened + timedelta(days=20)) == 0
    assert len(await _held(db_session)) == 2
    assert await held_text.sweep(db_session, opened + timedelta(days=21, minutes=1)) == 2
    assert await _held(db_session) == []
    row = (await db_session.execute(text("SELECT status, read_name, read_headline FROM linkedin_suggestion"))).one()
    assert row == ("pending", None, None)  # what the read showed is not kept for good either
    assert await _tables_holding(db_session, "Held words 9917") == []


async def test_expired_lines_are_not_shown_on_the_card(db_session):
    rep, _ = await _setup(db_session)
    seen = utc_now_naive()  # the card reads the real clock, so the line is seen at the real clock: a fixed date would be expired by itself once 14 days have passed
    await watching.monitor(db_session, rep.user_id, _read(_them(), seen=seen), seen)
    assert len((await suggestions.pending(db_session, rep.user_id)).items[0].held) == 1  # shown while it is in date
    await db_session.execute(text("UPDATE linkedin_held_message SET expires_at = now() - interval '1 day'"))

    assert (await suggestions.pending(db_session, rep.user_id)).items[0].held == []


async def test_a_conversation_matched_by_address_is_never_held(db_session):
    rep = await rep_actor(db_session)
    contact = await _contact(db_session, await _campaign_step(db_session, rep))
    await suggestions.learn(db_session, rep.user_id, contact.id, person_key(MEMBER), "member_id", SEEN)

    await watching.monitor(db_session, rep.user_id, _read(_them()), SEEN)

    assert await _held(db_session) == []
    assert [words for words, _ in await _activities(db_session, contact.id)] == [SECRET]  # stored as a reply: the address is exact
