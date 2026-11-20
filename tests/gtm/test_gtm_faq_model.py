"""FAQ suggestions from meetings with the model extractor: a FAKE Claude client only (no real model call anywhere), the switch off by default, the daily cap, the privacy gates, the fall-backs to rules."""
from __future__ import annotations

import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from gtm.modules.faq import meeting_extract as ex
from gtm.modules.faq import meetings_source as source
from gtm.modules.faq import model_extract as me
from gtm.modules.faq import model_prompt, model_settings, suggest
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.mailboxes.privacy import UnsyncedMailboxesRecord
from gtm.platform import ai
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_faq_meetings import A, Q, call, transcript, two_calls
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

PAIRS = [{"question": q, "answer": a} for q, a in zip(Q, A, strict=True)]


class FakeModel:
    """A Claude client that answers with the given text and remembers what it was sent."""

    def __init__(self, reply: str | Exception | None = None):
        self.reply = json.dumps({"pairs": PAIRS}) if reply is None else reply
        self.sent: list[str] = []
        self.messages = SimpleNamespace(create=self.create)

    async def create(self, **kwargs):
        self.sent.append(kwargs["messages"][0]["content"])
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.reply)], usage=SimpleNamespace(input_tokens=10_000, output_tokens=1_000, cache_read_input_tokens=0, cache_creation_input_tokens=0))


async def turn_on(session, monkeypatch, client, cap=None):
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    await me.set_settings(session, True, cap)
    await session.flush()


async def suggestions(session):
    return list((await session.scalars(select(FaqSuggestionRecord))).all())


async def test_the_switch_is_off_by_default_and_then_no_model_is_called(db_session, monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)  # a client exists, the switch is off
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    assert await me.switch_on(db_session) is False
    reading = await source.read(db_session, now())
    assert fake.sent == [] and reading.method == "rules" and reading.note is None and len(reading.found) == 6
    assert await db_session.scalar(select(func.count()).select_from(ai.AiCall)) == 0


async def test_on_with_a_fake_model_pairs_flow_through_cleaning_grouping_and_the_note(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake)
    assert await suggest.run(db_session, now()) == 3
    rows = await suggestions(db_session)
    assert {r.question for r in rows} == set(Q) and {r.asked_count for r in rows} == {2} and {r.added_via for r in rows} == {"meeting"}
    assert len(fake.sent) == 2
    extras = (await suggest.last_extras(db_session))["meetings"]
    assert extras["method"] == "model" and extras["note"].startswith("model: Haiku 5.5, 2 calls, ~$0.0030 today")
    spent, calls = await me.spent_today(db_session)
    assert calls == 2 and spent == Decimal("0.003")


async def test_what_is_sent_has_no_names_emails_or_phone_numbers(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    body = transcript().replace("Thanks for joining everyone", "Thanks for joining Guest Beta, mail me at rep.alpha@beacon.li or call +91 98765 43210, see https://beacon.li/x")
    await call(db_session, owner=rep.user_id, text_=body)
    await turn_on(db_session, monkeypatch, fake)
    await source.read(db_session, now())
    sent = fake.sent[0]
    assert "Client:" in sent and "Rep:" in sent
    for bad in ("Guest Beta:", "Rep Alpha:", "@beacon.li", "98765", "https://"):
        assert bad not in sent
    assert "[email]" in sent and "[phone]" in sent and "[link]" in sent and len(sent) <= model_prompt.MAX_CHARS + len("Transcript:\n")


async def test_a_pair_the_model_leaves_a_name_or_figure_in_is_cleaned_away(db_session, monkeypatch):
    bad = [{"question": "Does Beacon connect to the tools Globex uses every day?", "answer": A[0]}, {"question": Q[1], "answer": "It takes about 3 weeks for Guest Beta and the team to be live."}, PAIRS[2]]
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await turn_on(db_session, monkeypatch, FakeModel(json.dumps({"pairs": bad})))
    found = (await source.read(db_session, now())).found
    assert [c.question for c in found] == [Q[2]]


@pytest.mark.parametrize("reply", ["not json at all", '{"pairs": "x"}', "[]"])
async def test_malformed_json_is_ignored_and_the_rules_run_for_that_call(db_session, monkeypatch, reply):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await turn_on(db_session, monkeypatch, FakeModel(reply))
    reading = await source.read(db_session, now())
    assert reading.method == "model" and "rules used for 1 call (bad json x1)" in reading.note and len(reading.found) == 3


async def test_a_valid_reply_with_no_usable_item_gives_nothing_and_no_fallback(db_session, monkeypatch):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await turn_on(db_session, monkeypatch, FakeModel(json.dumps({"pairs": [1, {"question": 5}, {"question": "ok?"}]})))
    reading = await source.read(db_session, now())
    assert reading.found == [] and "rules used" not in reading.note


async def test_a_reached_cap_means_no_call_and_says_so(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake)
    ai.log_call(db_session, user_id=None, feature=me.FEATURE, model="claude-haiku-5-5", usage=SimpleNamespace(input_tokens=5_000_000, output_tokens=0), latency_ms=1, outcome="ok")  # about $0.50 already spent today
    await db_session.flush()
    reading = await source.read(db_session, now())
    assert fake.sent == [] and "cap reached ($0.50 a day)" in reading.note and "rules used for 2 calls (cap reached x2)" in reading.note
    assert len(reading.found) == 6, "the rules still read the calls"


async def test_the_cap_stops_calls_part_way_through_a_run(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake, cap=0.0015)  # one call costs 0.0015: the first goes, the second is refused
    reading = await source.read(db_session, now())
    assert len(fake.sent) == 1 and "cap reached" in reading.note


async def test_no_key_falls_back_to_rules_and_says_not_configured(db_session, monkeypatch):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await turn_on(db_session, monkeypatch, None)
    reading = await source.read(db_session, now())
    assert "not configured x1" in reading.note and len(reading.found) == 3


async def test_a_failing_call_falls_back_and_is_not_remembered(db_session, monkeypatch):
    fake = FakeModel(TimeoutError())
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    await turn_on(db_session, monkeypatch, fake)
    reading = await source.read(db_session, now())
    assert "timeout x1" in reading.note and len(reading.found) == 3
    fake.reply = json.dumps({"pairs": PAIRS})
    again = await source.read(db_session, now())
    assert len(fake.sent) == 2 and again.note.startswith("model: Haiku 5.5, 1 calls"), "tried again next time"


async def test_a_call_already_read_is_not_sent_again(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake)
    first = await source.read(db_session, now())
    second = await source.read(db_session, now())
    assert len(fake.sent) == 2 and "2 from memory" in second.note and len(second.found) == len(first.found) == 6


async def test_gated_calls_are_never_sent(db_session, monkeypatch):
    fake = FakeModel()
    rep = await rep_actor(db_session)
    owner = rep.user_id
    await two_calls(db_session, owner, internal=True)
    await two_calls(db_session, owner, internal=True, workspace="partner")
    for ws in (None, "partner"):  # Partnerships calls are read now, so the same gates are checked for both workspaces
        ignored = await call(db_session, owner=owner, text_=transcript(), **({"workspace": ws} if ws else {}))
        await db_session.execute(text("INSERT INTO meeting_ignores (id, meeting_id, created_by_id, created_at) VALUES (:i, :m, :u, :n)"), {"i": uuid.uuid4(), "m": ignored, "u": owner, "n": now()})
    await call(db_session, owner=owner, text_="Meeting notes\r\nGemini summary only, no turns here.")  # a summary-only call
    await call(db_session, owner=owner, text_=transcript(), attendees=[{"name": "Rep Alpha", "email": "rep.alpha@beacon.li"}, {"name": "Guest Beta", "email": "guest.beta@beacon.li"}])  # nobody outside Beacon
    await turn_on(db_session, monkeypatch, fake)
    await source.read(db_session, now())
    assert fake.sent == []
    other = await rep_actor(db_session)
    await two_calls(db_session, other.user_id)
    await two_calls(db_session, other.user_id, workspace="partner")
    row = await db_session.get(UnsyncedMailboxesRecord, 1)
    if row is None:
        db_session.add(UnsyncedMailboxesRecord(id=1, user_ids=[str(other.user_id)]))
    else:
        row.user_ids = [str(other.user_id)]
    await db_session.flush()
    await source.read(db_session, now())
    assert fake.sent == [], "not-synced rep's calls are never sent either"


def test_parse_keeps_only_plain_valid_pairs():
    ok = {"question": Q[0], "answer": A[0]}
    reply = "```json\n" + json.dumps({"pairs": [ok, {"question": "short?", "answer": A[1]}, {"question": Q[1], "answer": "x"}, {"question": "<b>" + Q[2], "answer": A[2]}, "junk", {"question": Q[1]}]}) + "\n```"
    assert me.parse(reply) == [(Q[0], A[0])]
    assert me.parse("nope") is None and me.parse('{"pairs": {}}') is None and me.parse('{"pairs": []}') == []


def test_the_selector_defaults_to_rules():
    assert ex.EXTRACTOR == "rules" and isinstance(ex.extractor(), ex.RulesExtractor)


async def test_the_switch_and_cap_are_admin_settings_defaulting_off(db_session, monkeypatch):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    first = await model_settings.get_faq_model_settings(db_session, admin)
    assert first.on is False and first.daily_cap_usd == 0.5 and first.spent_today_usd == 0
    with pytest.raises(Forbidden):
        await model_settings.put_faq_model_settings(model_settings.FaqModelSettingsChange(on=True), db_session, rep)
    changed = await model_settings.put_faq_model_settings(model_settings.FaqModelSettingsChange(on=True, daily_cap_usd=0.25), db_session, admin)
    assert changed.on is True and changed.daily_cap_usd == 0.25
