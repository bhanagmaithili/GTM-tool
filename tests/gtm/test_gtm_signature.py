"""Each person's own signature goes under everything they send, whichever way it goes, and a test mail reaches only them."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from app.api.v1.endpoints.personal_email_sync import save_personal_signature, send_personal_email, send_personal_test_mail
from app.core.exceptions import ValidationError
from app.models.user_email_connection import UserEmailConnection
from gtm.integrations.gmail import GmailError, with_signature
from gtm.modules.dealcycle import drafts, intake
from gtm.modules.outreach import actions, inboxes, page, sender
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import InboxSignature
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace
from tests.gtm.factories import make_account, make_user
from tests.gtm.test_gtm_deal_cycle import NOW, scene as deal_scene
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor, written
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, inboxes_of, moment, read_mail, scene, sessions_of, tick
from tests.gtm.test_gtm_own_mailbox import Tokens, on_a_deal, own_gmail

SIGNATURE = "**Ada Rep**\nBeacon | [beacon.li](https://beacon.li)"


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example,@beacon.li,@beacon.example,@trybeacon.co")
    monkeypatch.setattr(get_settings(), "gmail_client_id", "client")


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def sign_main(session, rep, words: str = SIGNATURE) -> None:
    await session.execute(text("UPDATE user_email_connections SET signature = :words WHERE user_id = :user"), {"words": words, "user": rep.user_id})
    await session.flush()


def test_a_signature_goes_under_the_words_once():
    assert with_signature("Hi Ana,\n\nHello.", "Ada\nBeacon") == "Hi Ana,\n\nHello.\n\nAda\nBeacon"
    assert with_signature("Hi Ana,\n\nHello.\n\nAda\nBeacon\n", "Ada\nBeacon") == "Hi Ana,\n\nHello.\n\nAda\nBeacon\n"
    assert with_signature("Hello.", None) == "Hello." and with_signature("Hello.", "  ") == "Hello."


async def test_a_person_writes_their_own_inbox_signature(db_session):
    rep, _, _ = await scene(db_session)
    inbox = (await inboxes_of(db_session, rep))[0]
    found = await inboxes.change_signature(db_session, rep, inbox.id, InboxSignature(signature=f"  {SIGNATURE}  "), utc_now_naive())
    assert next(row for row in found.inboxes if row.id == inbox.id).signature == SIGNATURE
    await inboxes.change_signature(db_session, rep, inbox.id, InboxSignature(signature="   "), utc_now_naive())
    assert inbox.signature is None


async def test_someone_elses_inbox_signature_isnt_theirs_to_change_or_see(db_session):
    rep, _, _ = await scene(db_session)
    other = await rep_actor(db_session, inboxes=0)
    inbox = (await inboxes_of(db_session, rep))[0]
    with pytest.raises(NotFound):
        await inboxes.change_signature(db_session, other, inbox.id, InboxSignature(signature="Mine"), utc_now_naive())


async def test_a_campaign_email_from_an_inbox_carries_the_one_they_wrote_with_its_formatting(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    for inbox in await inboxes_of(db_session, rep):
        inbox.signature = SIGNATURE
    await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    message = gmail.sent[0]["message"]
    assert "<strong>Ada Rep</strong>" in message.get_body(preferencelist=("html",)).get_content()
    assert "Ada Rep\nBeacon | beacon.li (https://beacon.li)" in gmail.sent[0]["text"]


async def test_email_to_someone_on_a_live_deal_carries_the_main_mailboxs_signature(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await sign_main(db_session, rep)
    for inbox in await inboxes_of(db_session, rep):
        inbox.signature = "The outreach inbox's own"
    await on_a_deal(db_session, contact)
    draft = await written(db_session, contact, "Hi Dana,\n\nHello there.")
    await actions.approve(db_session, rep, draft.id, moment())
    await sender.run_sends(sessions_of(db_session), gmail, moment(), tokens=Tokens)
    assert "Ada Rep" in gmail.sent[0]["text"] and "outreach inbox's own" not in gmail.sent[0]["text"]
    assert "ada@beacon.li" in gmail.sent[0]["message"]["From"]


async def test_a_signature_stands_in_for_the_sign_off_and_the_card_shows_it(db_session):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await sign_main(db_session, rep)
    await on_a_deal(db_session, contact)
    draft = await written(db_session, contact, "Hi Dana,\n\nHello there.")
    card = (await page.detail_of(db_session, draft.id, moment())).card
    assert card.sending_from.signature == SIGNATURE and "Best," not in card.body


async def test_a_deal_cycle_email_carries_it_and_the_card_says_so(db_session):
    ae, _, _, deal = await deal_scene(db_session, with_sdr=False)
    await own_gmail(db_session, ae, "ada@beacon.li")
    await sign_main(db_session, ae)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Hi Dana,\n\nThanks for today."}, NOW)
    assert "Best," not in draft.body
    await drafts.approve(db_session, ae, draft.id, NOW)
    mail = FakeGmail()
    await drafts.run_sends(db_session, mail, FakeWorkspace(), FakeTokens(), NOW)
    assert "Ada Rep" in mail.sent[0]["text"] and "<strong>Ada Rep</strong>" in mail.sent[0]["message"].get_body(preferencelist=("html",)).get_content()


async def _main_user(session, *, signature: str | None = None) -> SimpleNamespace:
    user_id = await make_user(session, role="ae", name="Ada Rep")
    now = utc_now_naive()
    session.add(UserEmailConnection(user_id=user_id, email_address="ada@beacon.li", token_data={"token": "t", "scopes": ["https://www.googleapis.com/auth/gmail.send"]}, is_active=True, connected_at=now, updated_at=now, signature=signature))
    await session.commit()
    return SimpleNamespace(id=user_id, name="Ada Rep")


@pytest.fixture
def sent_by_route(monkeypatch):
    sent: list[dict] = []

    async def fake(**fields):
        sent.append(fields)
        return {"status": "sent", "id": "g1", "thread_id": "t1", "message_id": "<m1@x>"}, fields["token_data"]

    monkeypatch.setattr("app.clients.gmail_sender.send_gmail_email", fake)
    return sent


async def test_the_email_window_signs_with_the_main_mailboxs_and_the_timeline_keeps_their_words(db_session, sent_by_route):
    user = await _main_user(db_session, signature=SIGNATURE)
    await make_account(db_session, name="Acme", domain="acme.example")
    await db_session.commit()
    await send_personal_email(db_session, user, {"to": "ana@acme.example", "subject": "Hello", "body": "Hi Ana"})
    assert sent_by_route[0]["body"] == f"Hi Ana\n\n{SIGNATURE}"


async def test_a_person_saves_their_main_signature_and_clears_it(db_session):
    user = await _main_user(db_session)
    assert (await save_personal_signature(db_session, user, {"signature": f" {SIGNATURE} "}))["signature"] == SIGNATURE
    assert (await save_personal_signature(db_session, user, {"signature": ""}))["signature"] is None
    with pytest.raises(ValidationError, match="too long"):
        await save_personal_signature(db_session, user, {"signature": "x" * 4001})


async def test_a_test_from_the_main_mailbox_goes_only_to_them_and_is_marked(db_session, sent_by_route):
    user = await _main_user(db_session, signature=SIGNATURE)
    went = await send_personal_test_mail(db_session, user)
    assert went == {"to": "ada@beacon.li", "sent_from": "ada@beacon.li"}
    mail = sent_by_route[0]
    assert mail["to"] == "ada@beacon.li" and mail["from_email"] == "ada@beacon.li" and mail["subject"].startswith("[Test]") and mail["as_person"] is True
    assert mail["body"].startswith("Hi Ada,") and SIGNATURE in mail["body"]


async def test_a_test_says_when_they_have_no_signature_yet(db_session, sent_by_route):
    await send_personal_test_mail(db_session, await _main_user(db_session))
    assert "no signature set" in sent_by_route[0]["body"]


async def test_outside_production_a_test_still_needs_an_allowed_address(db_session, sent_by_route, monkeypatch):
    user = await _main_user(db_session)
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example")
    with pytest.raises(ValidationError, match="Not sent"):
        await send_personal_test_mail(db_session, user)
    assert sent_by_route == []


async def _rep_with_inbox(session, status: str = "active") -> tuple[Actor, object]:
    rep = await rep_actor(session, inboxes=0)
    await session.execute(text("UPDATE users SET email = :email WHERE id = :id"), {"email": "ada.rep@beacon.li", "id": rep.user_id})
    inbox = await make_inbox(session, rep, "ada@trybeacon.co", status=status)
    inbox.signature = SIGNATURE
    await session.flush()
    return rep, inbox


async def test_a_test_from_an_inbox_goes_only_to_its_owner_and_nothing_counts_it(db_session, gmail):
    rep, inbox = await _rep_with_inbox(db_session)
    sent_before = (inbox.sent_today, inbox.sent_today_manual, inbox.sent_7d, inbox.next_send_at)
    drafts_before = await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord))
    went = await inboxes.send_test(db_session, rep, gmail, inbox.id, moment())
    assert went.to == "ada.rep@beacon.li" and went.sent_from == "ada@trybeacon.co"
    message = gmail.sent[0]["message"]
    assert message["To"] == "ada.rep@beacon.li" and "ada@trybeacon.co" in message["From"] and message["Subject"].startswith("[Test]")
    assert "<strong>Ada Rep</strong>" in message.get_body(preferencelist=("html",)).get_content()
    await db_session.refresh(inbox)
    assert (inbox.sent_today, inbox.sent_today_manual, inbox.sent_7d, inbox.next_send_at) == sent_before
    assert await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord)) == drafts_before


async def test_reading_the_test_back_from_the_inbox_doesnt_count_either(db_session, gmail):
    rep, inbox = await _rep_with_inbox(db_session)
    await inboxes.send_test(db_session, rep, gmail, inbox.id, moment())
    gmail.arrives("g1", labels=("SENT",), thread_id="t1", from_="Ada Rep <ada@trybeacon.co>", to="ada.rep@beacon.li", subject="[Test] How your email looks", message_id="<g1@mail.test>", text_body="This is a test")
    await read_mail(db_session, gmail, moment())
    await db_session.refresh(inbox)
    assert inbox.sent_today_manual == 0


@pytest.mark.parametrize(("status", "says"), [("warming", "warming up"), ("paused", "can't send"), ("disconnected", "can't send")])
async def test_an_inbox_that_cant_send_doesnt_send_a_test(db_session, gmail, status, says):
    rep, inbox = await _rep_with_inbox(db_session, status)
    with pytest.raises(Unprocessable, match=says):
        await inboxes.send_test(db_session, rep, gmail, inbox.id, moment())
    assert gmail.sent == []


async def test_an_admin_cant_send_a_test_from_someone_elses_inbox(db_session, gmail):
    _, inbox = await _rep_with_inbox(db_session)
    admin = await rep_actor(db_session, role="admin", inboxes=0)
    with pytest.raises(Forbidden):
        await inboxes.send_test(db_session, admin, gmail, inbox.id, moment())
    assert gmail.sent == []


async def test_a_failed_test_says_why(db_session, gmail):
    rep, inbox = await _rep_with_inbox(db_session)
    gmail.fail_send = GmailError("Google says no.")
    with pytest.raises(Unprocessable, match="Google says no"):
        await inboxes.send_test(db_session, rep, gmail, inbox.id, moment())

