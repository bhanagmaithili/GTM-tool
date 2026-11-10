"""A client's email is read once for whether it needs an answer from us, and "waiting on us" follows that (Leadoo, 9 Nov)."""
from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace

import anthropic
from sqlalchemy import text

from gtm.modules.dealcycle import emails
from gtm.modules.engagement import answer, asks, store
from gtm.platform import ai
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, make_account, make_deal, make_user

NOW = utc_now_naive()
SIGNATURE = "Helen Azoia\nHead of Marketing, Leadoo\n+358 40 123 4567\nhttps://leadoo.example"


class Said:
    """A Claude client that answers with the tool call, and remembers what it was asked."""

    def __init__(self, needs: bool | Exception):
        self.needs, self.asked = needs, []
        self.messages = SimpleNamespace(create=self.create)

    async def create(self, **kwargs):
        self.asked.append(kwargs["messages"][0]["content"])
        if isinstance(self.needs, Exception):
            raise self.needs
        block = SimpleNamespace(type="tool_use", input={"needs_answer": self.needs, "why": "x"})
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=300, output_tokens=30, cache_read_input_tokens=0, cache_creation_input_tokens=0))


def _use(monkeypatch, client):
    monkeypatch.setattr(ai, "claude_client", lambda: client)


async def test_a_thank_you_needs_no_answer_and_a_question_does(db_session, monkeypatch):
    _use(monkeypatch, Said(False))
    assert await answer.read(db_session, "Re: Recap", "Looks good, thank you!") is False
    _use(monkeypatch, Said(True))
    assert await answer.read(db_session, "Re: Recap", "Can you send the revised pricing by Friday?") is True


async def test_only_the_fresh_words_are_sent_without_the_thread_the_signature_or_addresses(db_session, monkeypatch):
    client = Said(False)
    _use(monkeypatch, client)
    body = f"Looks good, thank you! Mail me at helen@leadoo.example\n\nBest,\n{SIGNATURE}\n\nOn Mon, Nov 9, 2026 at 9:00 AM Sam <sam@beacon.li> wrote:\n> Can you confirm the Friday walkthrough?"
    await answer.read(db_session, "Re: Recap", body)
    [sent] = client.asked
    assert "Looks good, thank you!" in sent and "Friday walkthrough" not in sent and "Head of Marketing" not in sent and "@" not in sent
    assert "Recap" not in sent and "Subject" not in sent  # the subject isn't sent: "3 quick questions" made a thank-you read as a request


async def test_a_calendar_notice_needs_no_model_and_an_unreadable_message_is_none(db_session, monkeypatch):
    client = Said(True)
    _use(monkeypatch, client)
    assert await answer.read(db_session, "New Time Proposed: Leadoo X Beacon", "Helen proposed a new time") is False and client.asked == []
    assert await answer.read(db_session, "Re: x", "") is None and client.asked == []


async def test_when_it_cannot_run_it_says_none_and_nothing_goes_wrong(db_session, monkeypatch):
    _use(monkeypatch, None)  # no AI configured
    assert await answer.read(db_session, "Re: x", "Can you send it?") is None
    _use(monkeypatch, Said(anthropic.APIConnectionError(request=None)))
    assert await answer.read(db_session, "Re: x", "Can you send it?") is None
    _use(monkeypatch, Said(True))
    monkeypatch.setattr(answer, "DAILY_CAP", 0)  # the day's cap reached
    assert await answer.read(db_session, "Re: x", "Can you send it?") is None


async def _deal(session):
    ae = await make_user(session, role="ae", name="Ada", email=f"ada-{uuid.uuid4().hex[:6]}@beacon.li")
    account = await make_account(session, name="Leadoo", domain="leadoo.example", assigned_to_id=ae)
    return await make_deal(session, account, name="Leadoo - Beacon", stage="demo_done", assigned_to_id=ae)


async def _metadata(session, activity_id):
    return (await session.execute(text("SELECT metadata FROM activities WHERE id = :id"), {"id": activity_id})).scalar_one()


async def test_a_client_email_is_read_once_and_the_answer_kept_on_it(db_session):
    deal = await _deal(db_session)
    theirs = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="helen@leadoo.example", email_to="ada@beacon.li", email_subject="Re: Recap", content="Looks good, thank you!", created_at=NOW - timedelta(hours=1), metadata={"gmail_thread_id": "t"})
    asked: list[str] = []

    async def no_answer_needed(session, subject, body, **_):
        asked.append(body)
        return False

    await emails.on_email(db_session, theirs, NOW, read=no_answer_needed)
    stored = (await _metadata(db_session, theirs))["needs_answer"]
    assert stored["answer"] is False and stored["v"] == answer.VERSION and (await _metadata(db_session, theirs))["gmail_thread_id"] == "t"  # the rest of the metadata stays
    await emails.on_email(db_session, theirs, NOW, read=no_answer_needed)
    assert asked == ["Looks good, thank you!"]  # not asked again


async def test_nothing_is_kept_when_it_cant_be_read_and_our_own_email_or_a_dry_run_is_never_read(db_session):
    deal = await _deal(db_session)
    theirs = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="helen@leadoo.example", email_to="ada@beacon.li", email_subject="Re: x", content="Can you send the deck?", created_at=NOW - timedelta(hours=1), metadata={})
    ours = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="ada@beacon.li", email_to="helen@leadoo.example", email_subject="Deck", content="Here it is.", created_at=NOW - timedelta(hours=2), metadata={})
    calls: list[str] = []

    async def cannot(session, subject, body, **_):
        calls.append(body)
        return None

    await emails.on_email(db_session, theirs, NOW, read=cannot)
    await emails.on_email(db_session, ours, NOW, read=cannot)
    await emails.on_email(db_session, theirs, NOW, read=cannot, apply=False)
    assert calls == ["Can you send the deck?"] and "needs_answer" not in await _metadata(db_session, theirs)


def test_the_stored_answer_decides_and_without_one_the_plain_reading_does():
    long_thanks = "Thank you so much for the recap, it was very helpful to the whole team and we are all happy with how the call went and what we agreed to do next week"
    assert asks.is_ack("Re: x", "Can you send it?", read=False) is True      # the model said nothing is needed
    assert asks.is_ack("Re: x", "We have a few changes to the contract and would like to talk them through", read=True) is False   # the model said an answer is needed
    assert asks.is_ack("Re: x", long_thanks, read=False) is True             # no word limit when it has been read
    assert asks.is_ack("Re: x", "Looks good, thank you!") is True            # unread: the plain reading
    assert asks.is_ack("Re: x", f"Looks good, thank you!\n\nBest,\n{SIGNATURE}") is True   # a signature doesn't make it long
    assert asks.is_ack("Re: x", "Can you send the deck?") is False
    assert asks.is_ack("New Time Proposed: x", "", read=True) is True        # a calendar notice never waits


async def test_the_tool_counts_what_it_would_read_without_changing_anything_then_reads_it(db_session, monkeypatch, capsys):
    from gtm.tools import read_client_emails

    deal = await _deal(db_session)
    theirs = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="helen@leadoo.example", email_to="ada@beacon.li", email_subject="Re: Recap", content="Looks good, thank you!", created_at=NOW - timedelta(days=2), metadata={})
    already = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="helen@leadoo.example", email_to="ada@beacon.li", email_subject="Re: x", content="Hi", created_at=NOW - timedelta(days=2), metadata={"needs_answer": {"v": 1, "answer": True}})
    assert [row.id for row in await read_client_emails.unread(db_session, NOW, 14)] == [theirs]  # not the one already read, not outside the days
    assert 0 < read_client_emails.estimate(1000) < 1  # well under a dollar for a thousand reads
    _use(monkeypatch, Said(False))
    await emails.on_email(db_session, theirs, NOW)  # what the sync does for a new email
    assert (await _metadata(db_session, theirs))["needs_answer"]["answer"] is False and (await _metadata(db_session, already))["needs_answer"]["answer"] is True


async def test_rereading_replaces_a_stored_answer_for_the_email_that_leaves_a_deal_waiting(db_session):
    """Leadoo, 10 Nov: a thank-you read as 'needs an answer' under a subject about questions; read again with the fixed prompt, the stored answer is replaced."""
    from gtm.tools import read_client_emails

    deal = await _deal(db_session)
    ours = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="ada@beacon.li", email_to="helen@leadoo.example", email_subject="Recap", content="Here is the recap.", created_at=NOW - timedelta(days=4), metadata={})
    thanks = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="helen@leadoo.example", email_to="ada@beacon.li", email_subject="Re: Recap and 3 quick questions", content="Looks good, thank you!\r\n\r\nHelen", created_at=NOW - timedelta(days=3), metadata={"event_type": "reply_received", "needs_answer": {"v": 1, "answer": True}})
    del ours
    assert (await read_client_emails.waiting(db_session, NOW)) == [thanks]  # the stored yes leaves the deal waiting
    asked: list[str] = []

    async def now_no(session, subject, body, **_):
        asked.append(body)
        return False

    await emails.on_email(db_session, thanks, NOW, read=now_no)
    assert asked == [] and (await _metadata(db_session, thanks))["needs_answer"]["answer"] is True  # a stored answer is not asked again...
    await emails.on_email(db_session, thanks, NOW, read=now_no, reread=True)
    assert asked == ["Looks good, thank you!\r\n\r\nHelen"] and (await _metadata(db_session, thanks))["needs_answer"]["answer"] is False  # ...unless it is read again on purpose
    store._DEALS.clear()  # the board's cache is keyed by the rows' transaction ids, which don't change inside one test transaction; in production the update changes them
    assert (await read_client_emails.waiting(db_session, NOW)) == []  # the deal is no longer waiting

