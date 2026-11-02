"""The AI's read of how a message sounds: it warns and never stops anything, it's paid for once per draft's words, and with the AI off, slow, failing or over its cap the rules still run and the box says so."""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from sqlalchemy import func, select

from gtm.modules.outreach import actions, page, tone_read
from gtm.modules.outreach.schemas import DraftEdit
from gtm.platform import ai
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_outreach import written
from tests.gtm.test_gtm_outreach_sending import fresh, moment, new_step, reachable, reply_step, scene  # noqa: F401

WORDS = "Hi Dana,\n\nI noticed your team has been growing, and I wanted to tell you all about what Beacon does.\n\nBest,\nAda"
FLAG = "It's all about Beacon. Start with something about them."


class FakeAi:
    """Claude's messages.create, answering as told and keeping what it was asked."""

    def __init__(self, flags=(FLAG,), *, wait: float = 0, fail: Exception | None = None):
        self.calls: list[dict] = []
        self.flags, self.wait, self.fail = list(flags), wait, fail
        self.messages = self

    async def create(self, **request):
        self.calls.append(request)
        if self.wait:
            await asyncio.sleep(self.wait)
        if self.fail:
            raise self.fail
        usage = SimpleNamespace(input_tokens=500, output_tokens=40, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input={"flags": self.flags})], usage=usage)


@pytest.fixture
def client(monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    return fake


async def rows_of(session) -> list[ai.AiCall]:
    await session.flush()
    return list((await session.scalars(select(ai.AiCall).where(ai.AiCall.feature == tone_read.FEATURE))).all())


async def test_a_read_gives_plain_flags_and_is_its_own_row_in_ai_usage(db_session, client):
    user = await make_user(db_session, role="ae", name="Ada Rep")
    found = await tone_read.read(db_session, user_id=user, words=WORDS, kind="email")
    assert found.ran and found.flags == (FLAG,)
    row, = await rows_of(db_session)
    assert row.user_id == user and row.outcome == "ok" and row.input_tokens == 500 and row.cost_usd > 0
    # Asked to use the same cheap read as a meeting's notes, in one call that has to answer through the tool.
    assert client.calls[0]["model"] == "claude-haiku-5-5" and client.calls[0]["tool_choice"]["name"] == "say_how_it_reads"


async def test_flags_are_kept_short_few_and_not_what_the_rules_already_said(db_session, monkeypatch):
    long = "word " * 80
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi(["  Already   said ", "One", "one", "Two", long, "Five", ""]))
    found = await tone_read.read(db_session, user_id=None, words=WORDS, kind="email", known=("Already said",))
    assert found.flags[:2] == ("One", "Two") and len(found.flags) == 3 and len(found.flags[2]) <= tone_read.FLAG_CHARS


async def test_a_short_message_isnt_worth_paying_to_read(db_session, client):
    found = await tone_read.read(db_session, user_id=None, words="Sounds good, thanks!", kind="email")
    assert found.ran and found.flags == () and client.calls == [] and await rows_of(db_session) == []


async def test_only_their_own_words_are_read_not_the_email_they_answer(db_session, client):
    quoted = f"{WORDS}\n\nOn Tue, Nov 3, 2026 at 9:00 AM Dana Lee <dana@acme.example> wrote:\n> Please remove me from anything about pricing."
    await tone_read.read(db_session, user_id=None, words=quoted, kind="email")
    assert "remove me" not in client.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize(
    ("ai_client", "note", "outcome"),
    [
        (None, tone_read.OFF, None),
        (FakeAi(fail=anthropic.APIConnectionError(request=httpx.Request("POST", "https://x.example"))), tone_read.FAILED, "error"),
        (FakeAi(wait=5), tone_read.SLOW, "timeout"),
    ],
)
async def test_with_the_ai_off_failing_or_slow_it_says_it_didnt_run(db_session, monkeypatch, ai_client, note, outcome):
    monkeypatch.setattr(ai, "claude_client", lambda: ai_client)
    started = datetime.now()
    found = await tone_read.read(db_session, user_id=None, words=WORDS, kind="email", wait=0.05)
    assert not found.ran and found.flags == () and found.note == note
    assert (datetime.now() - started).total_seconds() < 2
    assert [row.outcome for row in await rows_of(db_session)] == ([outcome] if outcome else [])


async def test_a_batch_cant_run_past_the_hourly_cap(db_session, client, monkeypatch):
    monkeypatch.setattr(tone_read, "HOURLY_CAP", 2)
    results = [await tone_read.read(db_session, user_id=None, words=WORDS, kind="email") for _ in range(3)]
    await db_session.flush()
    assert [result.ran for result in results] == [True, True, False] and results[2].note == tone_read.CAPPED
    assert len(client.calls) == 2
    assert await db_session.scalar(select(func.count()).select_from(ai.AiCall).where(ai.AiCall.feature == tone_read.FEATURE)) == 2


async def test_a_spent_ai_budget_stops_the_read_and_says_so(db_session, client, monkeypatch):
    async def spent(session):
        return "Used up"

    monkeypatch.setattr(ai, "workspace_blocked", spent)
    found = await tone_read.read(db_session, user_id=None, words=WORDS, kind="email")
    assert not found.ran and found.note == tone_read.BUDGET and client.calls == []


async def _open_draft(session, body: str = WORDS):
    rep, contact, _ = await scene(session, [new_step(), reply_step()])
    return rep, await written(session, contact, body)


async def _card_of(session, rep, draft):
    return (await page.detail_of(session, draft.id, moment())).card


async def test_a_draft_is_read_once_for_its_words_and_a_page_load_reads_nothing(db_session, client):
    rep, draft = await _open_draft(db_session)
    await page.build(db_session, rep, None, "UTC", moment())
    card = await _card_of(db_session, rep, draft)
    assert client.calls == [] and card.message_check.tone_read is False and FLAG not in card.message_check.flags

    first = await actions.read_tone(db_session, rep, draft.id, moment())
    again = await actions.read_tone(db_session, rep, draft.id, moment())
    assert first.ran and first.flags == [FLAG] and again.flags == [FLAG] and len(client.calls) == 1

    card = await _card_of(db_session, rep, draft)
    assert card.message_check.tone_read is True and FLAG in card.message_check.flags
    assert len(client.calls) == 1


async def test_its_read_again_when_the_words_change_but_not_when_only_the_spacing_does(db_session, client):
    rep, draft = await _open_draft(db_session)
    await actions.read_tone(db_session, rep, draft.id, moment())
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=WORDS.replace("\n\n", "\n\n\n")), moment())
    await actions.read_tone(db_session, rep, draft.id, moment())
    assert len(client.calls) == 1
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=WORDS.replace("growing", "hiring")), moment())
    assert (await _card_of(db_session, rep, draft)).message_check.tone_read is False
    await actions.read_tone(db_session, rep, draft.id, moment())
    assert len(client.calls) == 2


async def test_a_failed_read_keeps_nothing_so_its_tried_again(db_session, monkeypatch):
    rep, draft = await _open_draft(db_session)
    broken = FakeAi(fail=anthropic.APIConnectionError(request=httpx.Request("POST", "https://x.example")))
    monkeypatch.setattr(ai, "claude_client", lambda: broken)
    found = await actions.read_tone(db_session, rep, draft.id, moment())
    assert not found.ran and found.note == tone_read.FAILED and "tone_read" not in (draft.inputs or {})
    working = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: working)
    assert (await actions.read_tone(db_session, rep, draft.id, moment())).flags == [FLAG]


async def test_a_flag_never_stops_approve_and_the_sender_never_reads(db_session, client):
    rep, draft = await _open_draft(db_session)
    await actions.read_tone(db_session, rep, draft.id, moment())
    await actions.approve(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert draft.status == "approved" and len(client.calls) == 1


async def test_a_reps_own_words_are_read_when_they_ask_and_it_stops_nothing(api, db_session, client):
    rep_id = await make_user(db_session, role="ae", name="Ada Rep")
    answer = await api.post("/api/v2/outreach/message-tone", json={"body": WORDS, "channel": "email"}, headers=bearer(token_for(rep_id, "ae")))
    assert answer.status_code == 200 and answer.json() == {"ran": True, "flags": [FLAG], "note": None}
    row, = await rows_of(db_session)
    assert row.user_id == rep_id


async def test_the_message_check_itself_spends_nothing(api, db_session, client):
    rep_id = await make_user(db_session, role="ae", name="Ada Rep")
    answer = await api.post("/api/v2/outreach/message-check", json={"body": WORDS, "channel": "email"}, headers=bearer(token_for(rep_id, "ae")))
    assert answer.status_code == 200 and client.calls == []


def test_the_same_words_are_the_same_read_however_theyre_spaced():
    assert tone_read.words_key("Hi Dana,\n\nHello there.") == tone_read.words_key("Hi Dana,\nHello   there.\n")
    assert tone_read.words_key("Hi Dana,\n\nHello there.") != tone_read.words_key("Hi Dana,\n\nHello you.")

