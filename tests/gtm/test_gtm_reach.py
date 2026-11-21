"""Whether Email, Call and LinkedIn are live for someone, and the check every send from a person's Gmail goes through."""
from __future__ import annotations

import base64
import email
import email.policy
import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.v1.endpoints.personal_email_sync import send_personal_email
from app.core.exceptions import ValidationError
from app.models.activity import Activity
from app.models.user_email_connection import UserEmailConnection
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import reach
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


def person(**fields):
    blank = dict.fromkeys(("call_disposition", "account_status", "sequence_status", "instantly_status", "linkedin_status", "email_status"))
    return SimpleNamespace(**{"do_not_contact": False, **blank, **fields})


@pytest.mark.parametrize(
    "fields",
    [{"do_not_contact": True}, {"call_disposition": "do_not_contact_dnc"}, {"account_status": "dnd"}, {"sequence_status": "unsubscribed"}, {"instantly_status": "unsubscribed"}, {"call_disposition": "connected_not_interested"}, {"linkedin_status": "meeting_rejected"}],
)
def test_someone_who_shouldnt_hear_from_us_has_nothing_live(fields):
    state = reach.reach_of(person(**fields))
    assert not state.email.live and not state.call.live and not state.linkedin.live
    assert state.email.reason


@pytest.mark.parametrize("fields", [{"sequence_status": "bounced"}, {"instantly_status": "bounced"}, {"email_status": "bounced"}])
def test_a_bad_address_only_stops_the_email(fields):
    state = reach.reach_of(person(**fields))
    assert not state.email.live and state.email.reason == reach.BOUNCED_ADDRESS
    assert state.call.live and state.linkedin.live


def test_a_bounce_doesnt_hide_that_they_said_no():
    state = reach.reach_of(person(instantly_status="bounced", call_disposition="connected_not_interested"))
    assert not state.call.live and not state.linkedin.live and state.email.reason == "Marked not interested."


@pytest.mark.parametrize(("fields", "word"), [({"sequence_status": "replied"}, "replied"), ({"account_status": "in_pipeline"}, "meeting"), ({"sequence_status": "meeting_booked"}, "meeting")])
def test_someone_who_replied_or_booked_can_still_be_answered(fields, word):
    state = reach.reach_of(person(**fields))
    assert state.email.live and state.call.live and state.linkedin.live
    assert word in state.note


def test_a_parked_account_counts_for_its_people():
    state = reach.reach_of(person(), SimpleNamespace(account_status="DND"))
    assert not state.email.live and state.email.reason == reach.DND_ACCOUNT


def test_addresses_come_out_of_names_and_commas():
    assert reach.addresses_in("Ana <Ana@Initech.example>, sam@initech.example", None, "sam@initech.example") == ["ana@initech.example", "sam@initech.example"]


async def test_the_page_can_ask_and_view_as_can_read_it(db_session, api):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Initech", domain="initech.example")
    stopped = await make_prospect(db_session, account, email="no@initech.example", do_not_contact=True)
    await db_session.commit()
    answer = await api.get(f"/api/v2/prospects/{stopped}/reach", headers=bearer(token_for(rep, "sdr")))
    assert answer.status_code == 200
    assert answer.json()["email"]["live"] is False and answer.json()["linkedin"]["reason"] == "Marked do not contact."
    assert (await api.get(f"/api/v2/prospects/{uuid.uuid4()}/reach", headers=bearer(token_for(rep, "sdr")))).status_code == 404


async def _gmail_user(session) -> SimpleNamespace:
    user_id = await make_user(session, role="ae")
    now = datetime.utcnow()
    session.add(UserEmailConnection(user_id=user_id, email_address="rep@beacon.example", token_data={"token": "t", "scopes": ["https://www.googleapis.com/auth/gmail.send"]}, is_active=True, connected_at=now, updated_at=now))
    await session.commit()
    return SimpleNamespace(id=user_id, name="The Rep")


@pytest.fixture
def gmail(monkeypatch):
    """What went to Gmail. Nothing leaves the test."""
    sent: list[dict] = []
    answers: list[dict] = []

    async def fake(**fields):
        sent.append(fields)
        answer = answers.pop(0) if answers else {"status": "sent", "id": "g1", "thread_id": "t1", "message_id": "<m1@x>"}
        return answer, fields["token_data"]

    monkeypatch.setattr("app.clients.gmail_sender.send_gmail_email", fake)
    monkeypatch.setenv("OUTREACH_NONPROD_RECIPIENTS", "@initech.example")
    from gtm.platform.config import get_settings

    get_settings.cache_clear()
    yield SimpleNamespace(sent=sent, answers=answers)
    get_settings.cache_clear()


async def test_a_send_lands_on_their_timeline_with_who_sent_it(db_session, gmail):
    user = await _gmail_user(db_session)
    account = await make_account(db_session, name="Initech", domain="initech.example")
    ana = await make_prospect(db_session, account, email="ana@initech.example")
    await db_session.commit()
    result = await send_personal_email(db_session, user, {"to": "ANA@initech.example", "subject": "Hello", "body": "Hi Ana"})
    assert result["status"] == "sent"
    assert gmail.sent[0]["from_email"] == "rep@beacon.example"
    row = (await db_session.scalars(select(Activity).where(Activity.contact_id == ana))).one()
    assert row.created_by_id == user.id and row.email_subject == "Hello" and row.event_metadata["sent_from_crm"] is True


@pytest.mark.parametrize(
    ("to", "cc"),
    [("no@initech.example", None), ("ana@initech.example", "no@initech.example"), ("Ana <no@INITECH.example>", None)],
)
async def test_do_not_contact_is_refused_however_its_addressed(db_session, gmail, to, cc):
    user = await _gmail_user(db_session)
    account = await make_account(db_session, name="Initech", domain="initech.example")
    await make_prospect(db_session, account, email="no@initech.example", do_not_contact=True)
    await db_session.commit()
    with pytest.raises(ValidationError, match="Marked do not contact"):
        await send_personal_email(db_session, user, {"to": to, "cc": cc, "subject": "Hello", "body": "Hi"})
    assert gmail.sent == []


async def test_a_parked_account_and_a_bad_address_are_refused(db_session, gmail):
    user = await _gmail_user(db_session)
    parked = await make_account(db_session, name="Parked", domain="initech.example")
    (await db_session.get(AccountRecord, parked)).account_status = "dnd"
    await make_prospect(db_session, parked, email="held@initech.example")
    live = await make_account(db_session, name="Live", domain="live.example")
    await make_prospect(db_session, live, email="gone@initech.example", email_status="bounced")
    await db_session.commit()
    with pytest.raises(ValidationError, match="account is marked do not contact"):
        await send_personal_email(db_session, user, {"to": "held@initech.example", "subject": "Hello", "body": "Hi"})
    with pytest.raises(ValidationError, match="bounced"):
        await send_personal_email(db_session, user, {"to": "gone@initech.example", "subject": "Hello", "body": "Hi"})
    assert gmail.sent == []


async def test_someone_who_replied_can_be_answered(db_session, gmail):
    user = await _gmail_user(db_session)
    account = await make_account(db_session, name="Initech", domain="initech.example")
    await make_prospect(db_session, account, email="ana@initech.example", sequence_status="replied")
    await db_session.commit()
    assert (await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Re: Hello", "body": "Thanks", "in_reply_to": "<a@x>"}))["status"] == "sent"
    assert gmail.sent[0]["in_reply_to"] == "<a@x>"


async def test_outside_production_only_listed_addresses_go(db_session, gmail):
    user = await _gmail_user(db_session)
    await db_session.commit()
    with pytest.raises(ValidationError, match="outside production"):
        await send_personal_email(db_session, user, {"to": "someone@elsewhere.example", "subject": "Hello", "body": "Hi"})
    assert gmail.sent == []


async def test_a_teammates_thread_id_falls_back_to_the_headers(db_session, gmail):
    user = await _gmail_user(db_session)
    await db_session.commit()
    gmail.answers.append({"status": "failed", "status_code": 404, "error": "Requested entity was not found."})
    result = await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Re: Hello", "body": "Thanks", "thread_id": "theirs", "in_reply_to": "<a@x>"})
    assert result["status"] == "sent"
    assert [call["thread_id"] for call in gmail.sent] == ["theirs", None]


async def test_a_failed_send_says_so_and_logs_nothing(db_session, gmail):
    user = await _gmail_user(db_session)
    await db_session.commit()
    gmail.answers.append({"status": "failed", "status_code": 500, "error": "Gmail is down"})
    with pytest.raises(ValidationError, match="Gmail is down"):
        await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Hello", "body": "Hi"})
    assert (await db_session.scalars(select(Activity).where(Activity.created_by_id == user.id))).first() is None


LONG_BLOCK = "We spoke about how the team runs implementations and where the delay sits, since most of it comes from configuration work that repeats on every project. Beacon takes that repeatable work off the consultants so they can spend their time with the customer instead. Teams usually see the difference in the first few projects they run this way. Would it be worth a short call next week?"


@pytest.mark.parametrize(("body", "says"), [(LONG_BLOCK, "one long block"), ("Hi Ana,\n\nSee you on {{meeting_date}}.\n\nBest,\nRep", "placeholder")])
async def test_a_rep_is_told_before_a_message_that_cant_be_read_goes_and_nothing_leaves(db_session, gmail, body, says):
    user = await _gmail_user(db_session)
    await db_session.commit()
    with pytest.raises(ValidationError, match=says):
        await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Hello", "body": body})
    assert gmail.sent == []


async def test_a_rep_sends_their_own_words_exactly_as_typed(db_session, gmail):
    user = await _gmail_user(db_session)
    await db_session.commit()
    await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Hello", "body": "quick one, are you free thursday?"})
    assert gmail.sent[0]["body"] == "quick one, are you free thursday?"


def _built(**fields):
    from app.clients.gmail_sender import _build_raw_message

    raw = _build_raw_message(from_email="rep@beacon.example", to="ana@initech.example", subject="Hello", from_name="Rep", include_footer=False, as_person=True, **fields)
    return email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=email.policy.default)


def test_the_email_windows_path_keeps_formatting_the_same_way_as_the_campaign_sender():
    sent = _built(body="Hi Ana,\n\n**Worth** a look: [our video](https://x.example/v)\n\n- one\n- two")
    assert sent.get_content_type() == "multipart/alternative"
    markup = sent.get_body(preferencelist=("html",)).get_content()
    assert '<strong>Worth</strong> a look: <a href="https://x.example/v">our video</a>' in markup and "<ul><li>one</li><li>two</li></ul>" in markup
    assert "font-family" not in markup and "style=" not in markup and "Sent by" not in markup
    plain = sent.get_body(preferencelist=("plain",)).get_content()
    assert "Worth a look: our video (https://x.example/v)" in plain and "**" not in plain


def test_the_email_windows_path_with_no_formatting_is_plain_text_alone():
    sent = _built(body="Hi Ana,\n\nAre you free on Thursday? https://x.example/v\n\nBest,\nRep")
    assert not sent.is_multipart() and sent.get_content_type() == "text/plain"


async def test_a_send_from_the_email_window_goes_as_a_person_and_the_timeline_reads_plain(db_session, gmail):
    user = await _gmail_user(db_session)
    account = await make_account(db_session, name="Initech", domain="initech.example")
    ana = await make_prospect(db_session, account, email="ana@initech.example")
    await db_session.commit()
    await send_personal_email(db_session, user, {"to": "ana@initech.example", "subject": "Hello", "body": "Hi Ana, **worth** a look"})
    assert gmail.sent[0]["as_person"] is True and gmail.sent[0]["body"] == "Hi Ana, **worth** a look"
    row = (await db_session.scalars(select(Activity).where(Activity.contact_id == ana))).one()
    assert row.content == "Hi Ana, worth a look"


def test_a_connected_calls_tone_is_its_dispositions_own_flag_and_an_unread_reply_is_other():
    from gtm.modules.analytics.reach_model import call_tone
    from gtm.modules.outreach.reply_tone import outcome_of

    assert call_tone({"positive": True, "spoke": True}) == "positive" and call_tone({"negative": True}) == "negative"
    assert call_tone({"callback": True}) == "other" and call_tone(None) == "other"
    assert outcome_of({"reply_tone": "positive", "reply_tone_confidence": "high"}) == "positive"
    assert outcome_of({"reply_tone": "negative", "reply_tone_confidence": "medium"}) == "negative"
    assert outcome_of({"reply_tone": "positive", "reply_tone_confidence": "low"}) == "other"  # not sure: never positive
    assert outcome_of({}) == "other" and outcome_of(None) == "other"  # not read yet: other, not positive
