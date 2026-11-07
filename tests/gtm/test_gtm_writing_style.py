"""F3-a: a rep's habits read from what they sent, proposed as plain rules; send days and times are for them to see and never go to the agent."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from gtm.modules.outreach import rep_habits, rep_learning
from gtm.modules.outreach.models import RepStyleNoteRecord
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import moment, scene, written

UTC = ZoneInfo("UTC")


def email(words: int = 40, greeting: str = "Hi Dana,", sign: str = "Best,") -> str:
    return f"{greeting}\n\n{' '.join(['word'] * words)}\n\n{sign}\nAda"


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 11, day, hour, 15)  # Nov 2 2026 is a Monday


def test_length_greeting_and_sign_off_are_noticed_only_with_enough_messages_behind_them():
    sent = [("email", at(2 + i % 3, 10), email(36 + i % 5)) for i in range(9)]
    found = {rule.key: rule for rule in rep_habits.habits(sent, UTC)["email"]}
    assert found["length:email"].text == "Your emails are usually about 40 words." and found["length:email"].evidence == 9
    assert found["greeting"].text == 'You usually open with "Hi {first name},".' and found["signoff"].text == 'You usually sign off with "Best,".'
    assert rep_habits.habits(sent[:7], UTC) == {}, "seven messages isn't a habit"


def test_a_mixed_habit_isnt_a_habit():
    sent = [("email", at(2, 10), email(greeting=("Hi Dana," if i % 2 else "Hello Dana,"), sign=("Best," if i % 2 else "Thanks,"))) for i in range(10)]
    keys = {rule.key for rule in rep_habits.habits(sent, UTC)["email"]}
    assert "greeting" not in keys and "signoff" not in keys and "length:email" in keys


def test_usual_send_days_and_times_are_noticed_in_the_workspace_clock():
    sent = [("email", at(3 + i % 3, 9 + i % 3), email()) for i in range(12)] + [("email", at(7, 15), email())]
    times = rep_habits.habits(sent, ZoneInfo("America/New_York"))["all"][0]
    assert times.key == "send:times" and "Tue, Wed, Thu" in times.text and "America/New_York" in times.text and "am" in times.text
    assert "all" not in rep_habits.habits(sent[:5], UTC)


def test_connection_notes_get_a_length_and_no_greeting_or_sign_off():
    sent = [("linkedin_connect", at(2, 10), " ".join(["word"] * 30)) for _ in range(8)]
    assert [rule.key for rule in rep_habits.habits(sent, UTC)["linkedin_connect"]] == ["length:linkedin_connect"]


async def test_a_sending_pattern_is_for_the_rep_to_see_and_never_goes_to_the_agent(db_session):
    rep = await rep_actor(db_session)
    for key, text, kind in (("send:times", "You usually send on Tue.", "all"), ("greeting", 'You usually open with "Hi {first name},".', "email"), ("send:times", "You usually send on Tue.", "email")):
        db_session.add(RepStyleNoteRecord(id=uuid.uuid4(), user_id=rep.user_id, message_type=kind, kind="rule", rule_key=key, text=text, evidence=10, status="active", created_at=moment(), updated_at=moment()))
    await db_session.flush()
    assert (await rep_learning.for_item(db_session, rep.user_id, "email"))["rep_rules"] == ['You usually open with "Hi {first name},".']


async def test_what_a_rep_sent_is_read_from_their_own_sent_drafts(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hi Dana,\n\nShort and plain.\n\nBest,\nAda", "Hello")
    draft.status, draft.sent_at = "sent", moment() - timedelta(days=1)
    other, other_contact, _ = await scene(db_session)
    await written(db_session, other_contact, "Never sent", "Hello")
    await db_session.flush()
    found = await rep_habits.sent_by_rep(db_session, moment())
    assert list(found) == [rep.user_id] and found[rep.user_id][0][0] == "email"


async def test_the_daily_run_stores_habits_as_proposed_and_keeps_the_reps_answer(db_session):
    rep, contact, enrollment = await scene(db_session)
    when = moment() - timedelta(days=2)
    for i in range(9):
        _, c, _ = await scene(db_session, rep=rep)
        draft = await written(db_session, c, email(40), "Hello")
        draft.status, draft.sent_at = "sent", when
    await db_session.flush()
    assert await rep_learning.derive_all(db_session, moment()) >= 1
    from sqlalchemy import select

    rows = (await db_session.scalars(select(RepStyleNoteRecord).where(RepStyleNoteRecord.kind == "rule", RepStyleNoteRecord.user_id == rep.user_id))).all()
    assert {row.rule_key for row in rows} >= {"length:email", "greeting", "signoff"} and {row.status for row in rows} == {"proposed"}
