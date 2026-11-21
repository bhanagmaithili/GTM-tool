"""The reply tone read: positive, negative or neither from a reply's own words, once per reply, off until switched on, and a rep's tag always wins."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.modules.analytics.campaign_funnel import reply_outcome
from gtm.modules.outreach import reply_tone, touches
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import ai
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_campaign_funnel import campaign, contact_in, replied, sent
from tests.gtm.test_gtm_outreach import rep_actor


class FakeAi:
    def __init__(self, tone="positive", confidence="high", why="Asks for a call", *, fail: Exception | None = None):
        self.calls: list[dict] = []
        self.answer, self.fail = {"tone": tone, "confidence": confidence, "why": why}, fail
        self.messages = self

    async def create(self, **request):
        self.calls.append(request)
        if self.fail:
            raise self.fail
        usage = SimpleNamespace(input_tokens=450, output_tokens=40, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=self.answer)], usage=usage)


async def reply_to(session, contact, enrollment, words: str, *, on: bool = True):
    now = utc_now_naive()
    activity = await touches.log_email(session, contact_id=contact, by=None, source="campaign", content=words, subject="Re: hi", sender="x@acme.example", to="rep@beacon.li", message_id=f"<{contact}@x>", metadata={"event": "reply_received", "event_type": "reply_received"}, now=now)
    await replied(session, enrollment, 1)
    if on:
        await reply_tone.set_on(session, True)
    await session.commit()
    return activity


async def outcome_of(session, enrollment) -> str | None:
    return await session.scalar(text("SELECT reply_outcome FROM enrollments WHERE id = :id"), {"id": enrollment.id})


async def outcome_id(session, enrollment_id) -> str | None:
    return await session.scalar(text("SELECT reply_outcome FROM enrollments WHERE id = :id"), {"id": enrollment_id})


async def scene(session):
    rep = await rep_actor(session)
    sequence = await campaign(session, rep, "Tone")
    contact, _, enrollment = await contact_in(session, rep, sequence, "Ann")
    await sent(session, enrollment, 1, 30)
    return contact, enrollment


def test_the_rules_for_what_counts():
    assert reply_outcome(None, None, "positive") == "positive"
    assert reply_outcome("negative", None, "positive") == "negative"  # a rep's tag outranks the read
    assert reply_outcome(None, "unsubscribed", "neutral") == "negative"
    assert reply_outcome(None, None, "neutral") == "other"
    assert reply_reads()


def reply_reads():
    assert reply_tone.clean({"tone": "positive", "confidence": "low", "why": "unclear"}).outcome == "neutral"
    assert reply_tone.clean({"tone": "negative", "confidence": "high", "why": "Asks to stop"}).outcome == "negative"
    assert reply_tone.clean({"tone": "angry"}) is None
    return True


async def test_a_new_reply_is_read_once_and_the_outcome_lands_on_the_campaign(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    activity = await reply_to(db_session, contact, enrollment, "Sounds interesting, can we talk Thursday?\n\nOn Mon, Ada wrote:\n> Hi, I'm Ada from Beacon")
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await reply_tone.run(db_session, utc_now_naive()) == 1
    assert await outcome_of(db_session, enrollment) == "positive"
    assert "Ada from Beacon" not in fake.calls[0]["messages"][0]["content"]  # the quoted email isn't what is read
    assert fake.calls[0]["model"] == "claude-haiku-5-5"
    meta = await db_session.scalar(text("SELECT metadata FROM activities WHERE id = :id"), {"id": activity})
    assert meta["reply_tone"] == "positive" and meta["reply_tone_by"] == "model" and meta["reply_tone_why"]
    assert await reply_tone.run(db_session, utc_now_naive()) == 0 and len(fake.calls) == 1
    row = (await db_session.scalars(select(ai.AiCall).where(ai.AiCall.feature == reply_tone.FEATURE))).one()
    assert row.outcome == "ok" and row.cost_usd > 0


async def test_nothing_is_read_until_it_is_switched_on(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Not interested, please stop", on=False)
    fake = FakeAi("negative")
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await reply_tone.run(db_session, utc_now_naive()) == 0 and fake.calls == []
    assert await outcome_of(db_session, enrollment) is None


async def test_an_unsure_read_is_stored_as_neutral_never_positive(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Maybe. Let me think about it.")
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi("positive", "low", "Unclear"))
    await reply_tone.run(db_session, utc_now_naive())
    assert await outcome_of(db_session, enrollment) == "neutral"


@pytest.mark.parametrize("failure", [asyncio.TimeoutError(), RuntimeError])
async def test_a_failed_read_leaves_the_reply_unread_and_is_tried_three_times(db_session, monkeypatch, failure):
    import anthropic
    import httpx

    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Yes please call me")
    error = failure if isinstance(failure, Exception) else anthropic.APIConnectionError(request=httpx.Request("POST", "https://x.test"))
    broken = FakeAi(fail=error)
    monkeypatch.setattr(ai, "claude_client", lambda: broken)
    for _ in range(5):
        await reply_tone.run(db_session, utc_now_naive())
    assert len(broken.calls) == reply_tone.MAX_TRIES and await outcome_of(db_session, enrollment) is None


async def test_with_the_ai_off_or_over_the_hourly_cap_nothing_is_read_and_nothing_breaks(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Yes please call me")
    monkeypatch.setattr(ai, "claude_client", lambda: None)
    assert await reply_tone.run(db_session, utc_now_naive()) == 0
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    monkeypatch.setattr(reply_tone, "HOURLY_CAP", 0)
    assert await reply_tone.run(db_session, utc_now_naive()) == 0 and fake.calls == []


async def test_the_funnel_counts_the_read_and_a_reps_tag_wins(db_session, monkeypatch, api):
    from tests.gtm.test_gtm_campaign_funnel import an_admin, get

    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence = await campaign(db_session, rep, "Read")
    cases = {}
    for first, read, tag in (("Ann", "positive", None), ("Bob", "positive", "negative"), ("Cy", "negative", None), ("Di", "neutral", None)):
        contact, _, enrollment = await contact_in(db_session, rep, sequence, first)
        await sent(db_session, enrollment, 1, 30)
        await replied(db_session, enrollment, 10, tone=tag)
        enrollment.reply_outcome = read
        cases[first] = enrollment
    await db_session.commit()
    row = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    assert (row["replies"], row["positive"], row["negative"], row["other"]) == (4, 1, 2, 1)
    assert (await db_session.scalar(select(EnrollmentRecord.reply_outcome).where(EnrollmentRecord.id == cases["Bob"].id))) == "positive"


async def test_the_backfill_dry_run_writes_a_sheet_and_stores_nothing_then_apply_fills_only_the_sheets_rows(db_session, tmp_path):
    from openpyxl import load_workbook

    from gtm.tools import reply_tone_backfill as tool

    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Yes, let's talk next week", on=False)
    tagged_contact, tagged = (await scene(db_session))
    await reply_to(db_session, tagged_contact, tagged, "Please stop emailing me", on=False)
    tagged.reply_tone = "negative"
    await db_session.commit()

    async def reader(session, words):
        return reply_tone.Read("positive" if "talk" in (words or "") else "negative", "high", "test")

    mine_id, tagged_id = enrollment.id, tagged.id
    path = str(tmp_path / "sheet.xlsx")
    assert await tool.dry_run(db_session, path, reader) >= 2
    rows = {r[0]: r for r in load_workbook(path).active.iter_rows(min_row=2, values_only=True)}
    mine, theirs = rows[str(mine_id)], rows[str(tagged_id)]
    assert mine[9] == "positive" and mine[13] == "positive" and mine[14] == "yes"
    assert theirs[12] == "negative" and theirs[14] == "no"
    assert await outcome_id(db_session, mine_id) is None  # the dry run stored nothing
    assert await tool.apply(db_session, path) >= 1
    assert await outcome_id(db_session, mine_id) == "positive" and await outcome_id(db_session, tagged_id) is None
    assert await tool.apply(db_session, path) == 0  # the second run does nothing


async def test_a_reply_with_no_campaign_is_read_and_booking_mail_is_not(db_session, monkeypatch):
    """S-1.2: every reply row is read, enrolment or not (LinkedIn by hand, inbox mail); an Appointment booked notice is never read."""
    from tests.gtm.factories import add_activity

    fake = FakeAi("positive", "high", "Asks for the invite")
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    contact, _ = await scene(db_session)  # a person in a campaign, but the replies below have no replied_at on it
    await reply_tone.set_on(db_session, True)
    now = utc_now_naive()
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", contact_id=contact, content="Please send the invite", created_at=now, metadata={"event": "reply_received", "event_type": "reply_received"})
    await add_activity(db_session, type="email", medium="email", source="personal_email_sync", contact_id=contact, content="You are booked", email_subject="Appointment booked: intro", email_from="noreply@acme.example", created_at=now, metadata={"raw_email_from": "noreply@acme.example"})
    await db_session.commit()
    assert await reply_tone.run(db_session, utc_now_naive()) == 1 and len(fake.calls) == 1
    tones = (await db_session.execute(text("SELECT metadata->>'reply_tone' FROM activities WHERE type = 'linkedin'"))).scalars().all()
    assert tones == ["positive"]
    assert await reply_tone.run(db_session, utc_now_naive()) == 0 and len(fake.calls) == 1


async def test_an_old_reply_with_no_campaign_is_not_read_even_with_the_backfill_on(db_session, monkeypatch):
    """No new backfill (CRM Agent, 21 Nov): the backfill window still covers campaign replies, but a reply with no campaign is read only while new."""
    from datetime import timedelta
    from tests.gtm.factories import add_activity

    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    contact, enrollment = await scene(db_session)
    await db_session.execute(text("UPDATE enrollments SET replied_at = NULL WHERE id = :id"), {"id": enrollment.id})
    await reply_tone.set_on(db_session, True)
    from gtm.modules.outreach import settings as outreach_settings
    await outreach_settings.save_state(db_session, {reply_tone.BACKFILL: True})
    old = utc_now_naive() - timedelta(days=20)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="watchtower", contact_id=contact, content="Old note", created_at=old, metadata={"event": "reply_received", "event_type": "reply_received"})
    await db_session.commit()
    assert await reply_tone.run(db_session, utc_now_naive()) == 0 and fake.calls == []


async def test_a_row_stopped_by_the_hourly_cap_keeps_its_tries_and_is_read_when_the_hour_turns(db_session, monkeypatch):
    """A cap-skipped row is not a failed try: it must not lose all three in three minutes (Build, 21 Nov)."""
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    contact, enrollment = await scene(db_session)
    activity = await reply_to(db_session, contact, enrollment, "Sounds good, let's talk")
    monkeypatch.setattr(reply_tone, "HOURLY_CAP", 0)
    for _ in range(reply_tone.MAX_TRIES + 2):
        assert await reply_tone.run(db_session, utc_now_naive()) == 0
    tries = await db_session.scalar(text("SELECT COALESCE((metadata->>'reply_tone_tries')::int, 0) FROM activities WHERE id = :id"), {"id": activity})
    assert tries == 0 and fake.calls == []
    monkeypatch.setattr(reply_tone, "HOURLY_CAP", 200)
    assert await reply_tone.run(db_session, utc_now_naive()) == 1


async def test_a_linkedin_reply_the_agent_reads_leaves_the_campaign_open_when_the_rep_carries_on(db_session, monkeypatch):
    """Only the rep ends a campaign: with the reply agent queued, the reply sets no replied_at, so Carry on resumes it."""
    from gtm.modules.linkedin_send import events
    from gtm.modules.outreach import replies
    from gtm.modules.prospects.models import ProspectRecord
    from gtm.modules.sequences import engine

    async def queued(*args, **kwargs):
        return True

    monkeypatch.setattr(replies, "received_on_linkedin", queued)
    contact, enrollment = await scene(db_session)
    person = await db_session.get(ProspectRecord, contact)
    now = utc_now_naive()
    await engine.pause(db_session, enrollment, until=None, reason="replied_handling_personally")
    await events._reply(db_session, person, enrollment.sender_id, "ext-1", "Let me think about it", now, now)
    await db_session.commit()
    await db_session.refresh(enrollment)
    assert enrollment.replied_at is None and enrollment.status == "paused"
    await engine.resume(db_session, enrollment, await engine.settings(db_session))
    await db_session.commit()
    await db_session.refresh(enrollment)
    assert enrollment.status == "active"
