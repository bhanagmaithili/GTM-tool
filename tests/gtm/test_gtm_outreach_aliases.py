"""Send-as aliases (spec 49 Phase B, the 49.9 acceptance list): connecting one through the main mailbox, sending as it, what comes back
through the main mailbox's own sync, the per-main-mailbox limit and the From on a Review & send card. Gmail is a fake throughout."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select, text

from gtm.integrations.gmail import MailMessage
from gtm.modules.outreach import inbox_health, inbox_limits
from gtm.modules.outreach import actions, alias_find, alias_send, alias_sync, aliases, capacity, from_choice, inbox_sync, inboxes, main_mailbox, page
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, new_step, reachable, reply_step, scene, sessions_of, tick, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord
_i = OutreachInboxRecord
FULL_SCOPES = [main_mailbox.SEND_SCOPE, main_mailbox.SETTINGS_SCOPE, "https://www.googleapis.com/auth/gmail.readonly"]


class AliasGmail(FakeGmail):
    """The main mailbox's Gmail: its sendAs list, and which token each send used."""

    def __init__(self) -> None:
        super().__init__()
        self.send_as = [
            {"sendAsEmail": "ada@beacon.li", "isPrimary": True, "verificationStatus": "accepted", "displayName": "Ada Rep"},
            {"sendAsEmail": "ada@beaconli.com", "displayName": "Ada at Beacon", "verificationStatus": "accepted", "signature": "<div>Ada Rep<br>Beacon</div>"},
            {"sendAsEmail": "ada@beaconli.co", "displayName": "Ada", "verificationStatus": "accepted"},
            {"sendAsEmail": "ada.pending@beaconli.com", "verificationStatus": "pending"},
            {"sendAsEmail": "ada@elsewhere.example", "verificationStatus": "accepted"},
            {"sendAsEmail": "sales@beacon.li", "verificationStatus": "accepted"},
        ]
        self.tokens: list[str] = []

    async def send_as_list(self, access_token: str) -> list[dict[str, Any]]:
        return list(self.send_as)

    async def send(self, access_token: str, raw: str, thread_id: str | None) -> dict[str, Any]:
        self.tokens.append(access_token)
        return await super().send(access_token, raw, thread_id)


@pytest.fixture
def gmail() -> AliasGmail:
    return AliasGmail()


async def connect_main(session, rep: Actor, *, scopes: list[str] | None = None, error: str | None = None) -> uuid.UUID:
    connection = uuid.uuid4()
    tokens = {"token": "main-access", "refresh_token": "main-refresh", "scopes": FULL_SCOPES if scopes is None else scopes, "expiry": (datetime.utcnow() + timedelta(days=30)).isoformat()}
    await session.execute(text(
        "INSERT INTO user_email_connections (id, user_id, email_address, token_data, backfill_completed, last_error, is_active, connected_at, updated_at) "
        "VALUES (:id, :u, 'ada@beacon.li', CAST(:t AS jsonb), true, :err, true, now(), now())"
    ), {"id": connection, "u": rep.user_id, "t": json.dumps(tokens), "err": error})  # fmt: skip
    return connection


async def outreach_domains(session, rep: Actor, **changes: Any) -> None:
    await _store(session, rep, {"outreach": {**outreach_settings(await engine.settings(session)), "domains": ["beaconli.com", "beaconli.co"], **changes}})


async def alias_rep(session, gmail: AliasGmail, *, mailboxes: int = 0, add: tuple[str, ...] = ("ada@beaconli.com",), **changes: Any) -> Actor:
    rep = await rep_actor(session, inboxes=mailboxes)
    await connect_main(session, rep)
    await outreach_domains(session, rep, **changes)
    for address in add:
        # Added a month back, so it's past the ramp and its campaigns can start.
        await aliases.add(session, rep, gmail, address, moment() - timedelta(days=30))
    return rep


async def alias_of(session, rep: Actor, address: str = "ada@beaconli.com") -> _i:
    return await session.scalar(select(_i).where(_i.user_id == rep.user_id, _i.email == address).execution_options(populate_existing=True))


# 49.3 Connecting


async def test_a_verified_alias_on_an_outreach_domain_connects_in_two_clicks_with_no_second_login(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=())
    found = await aliases.options(db_session, rep, gmail, moment())
    assert found.state == "ready" and found.main_email == "ada@beacon.li"
    usable = {option.address: option for option in found.options}
    assert usable["ada@beaconli.com"].usable and usable["ada@beaconli.com"].display_name == "Ada at Beacon" and usable["ada@beaconli.co"].usable
    assert not usable["ada@beacon.li"].usable and "main address" in usable["ada@beacon.li"].reason
    assert not usable["sales@beacon.li"].usable and "beacon.li" in usable["sales@beacon.li"].reason
    assert not usable["ada.pending@beaconli.com"].usable and "verified" in usable["ada.pending@beaconli.com"].reason
    assert not usable["ada@elsewhere.example"].usable and "outreach domain" in usable["ada@elsewhere.example"].reason

    view = await aliases.add(db_session, rep, gmail, "ada@beaconli.com", moment())
    alias = await alias_of(db_session, rep)
    assert (alias.kind, alias.status, alias.send_as_address, alias.from_name, alias.signature) == ("alias", "active", "ada@beaconli.com", "Ada at Beacon", "Ada Rep\nBeacon")
    assert alias.warmup_waived_at is not None and alias.oauth_refresh_token is None and alias.alias_verified_at is not None
    shown, = view.inboxes
    assert shown.kind == "alias" and shown.sends_through == "ada@beacon.li"
    assert gmail.refreshes == 0  # The main mailbox's own token, no second Google login.
    with pytest.raises(Unprocessable, match="already an outreach identity"):
        await aliases.add(db_session, rep, gmail, "ada@beaconli.com", moment())


async def test_unverified_and_beacon_li_aliases_cannot_be_chosen(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=())
    for address in ("ada.pending@beaconli.com", "sales@beacon.li", "ada@beacon.li", "ada@elsewhere.example"):
        with pytest.raises(Unprocessable):
            await aliases.add(db_session, rep, gmail, address, moment())
    with pytest.raises(Unprocessable, match="doesn't list"):
        await aliases.add(db_session, rep, gmail, "nobody@beaconli.com", moment())


async def test_there_is_no_limit_on_how_many_inboxes_and_aliases_a_rep_has(db_session, gmail):
    rep = await alias_rep(db_session, gmail, mailboxes=1)
    assert (await alias_of(db_session, rep)).kind == "alias"
    found = await aliases.options(db_session, rep, gmail, moment())
    assert found.state == "ready"  # a mailbox and an alias, and a second alias still goes in
    await aliases.add(db_session, rep, gmail, "ada@beaconli.co", moment())
    assert (await alias_of(db_session, rep, "ada@beaconli.co")).kind == "alias"


async def test_no_main_mailbox_or_an_older_consent_says_why_and_never_fails_silently(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    await outreach_domains(db_session, rep)
    none = await aliases.options(db_session, rep, gmail, moment())
    assert none.state == "no_mailbox" and none.note == "Reconnect your mailbox first."
    await connect_main(db_session, rep, scopes=[main_mailbox.SEND_SCOPE, "https://www.googleapis.com/auth/gmail.readonly"])
    old = await aliases.options(db_session, rep, gmail, moment())
    assert old.state == "needs_consent" and "Allow sending" in old.note and old.options == []
    other = await rep_actor(db_session, inboxes=0)
    await connect_main(db_session, other, error="invalid_grant: Token has been expired or revoked.")
    assert (await aliases.options(db_session, other, gmail, moment())).state == "no_mailbox"


async def test_partnerships_reps_find_and_add_aliases_as_sales_reps_do(db_session, gmail):
    """Rakesh, 12 Nov: aliases must work in Partnerships. No switch, no hidden flag: whoever can have an outreach inbox can have aliases."""
    rep = await alias_rep(db_session, gmail, add=())
    partner = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, capabilities=frozenset({workspace.CAPABILITY}))
    assert outreach_settings(await engine.settings(db_session))["aliases_in_partnerships"] is False  # the old switch, off, no longer read
    workspace.scope(db_session, workspace.PARTNER)
    try:
        assert (await alias_find.find(db_session, rep.user_id, gmail, moment()))["found"] == 2
        found = await aliases.options(db_session, partner, gmail, moment())
        assert found.state == "ready" and {option.address for option in found.options if option.usable} == {"ada@beaconli.com", "ada@beaconli.co"}
        await aliases.add(db_session, partner, gmail, "ada@beaconli.com", moment())
    finally:
        workspace.scope(db_session, workspace.SALES)
    assert (await alias_of(db_session, rep)).status == "active"


# 49.4 Sending


async def test_an_approved_email_goes_from_the_alias_through_the_main_mailbox_and_the_next_keeps_alias_and_thread(db_session, gmail):
    rep = await alias_rep(db_session, gmail)
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step()], rep=rep)
    first = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, first)
    alias = await alias_of(db_session, rep)
    assert first.status == "sent" and first.outreach_inbox_id == alias.id and gmail.tokens == ["main-access"]
    message = gmail.sent[0]
    assert message["message"]["From"] == "Ada at Beacon <ada@beaconli.com>" and "Ada Rep\nBeacon" in message["text"]
    assert alias.sent_today == 1

    second = await approved(db_session, rep, contact, moment(days=1), body="Following up, Dana", subject=None)
    second.thread = "reply"
    await tick(db_session, gmail, moment(days=1))
    await fresh(db_session, second)
    assert second.status == "sent" and second.outreach_inbox_id == alias.id
    assert gmail.sent[1]["message"]["From"] == "Ada at Beacon <ada@beaconli.com>" and gmail.sent[1]["thread_id"] == first.gmail_thread_id


async def test_gmail_refusing_the_from_pauses_the_alias_and_returns_the_draft_with_the_reason(db_session, gmail):
    rep = await alias_rep(db_session, gmail)
    rep, contact, _ = await scene(db_session, rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    gmail.send_as = [item for item in gmail.send_as if item["sendAsEmail"] != "ada@beaconli.com"]
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    alias = await alias_of(db_session, rep)
    assert gmail.sent == []
    assert alias.status == "paused" and alias.paused_reason == f"{alias_send.REFUSED}." and alias.sent_today == 0
    assert draft.status == "draft" and alias_send.REFUSED in draft.error and draft.outreach_inbox_id is None
    bell = (await db_session.execute(text("select title from notifications where user_id = :u and type = 'outreach_from_refused'"), {"u": rep.user_id})).scalar_one()
    assert alias_send.REFUSED in bell


async def test_over_the_per_mailbox_limit_the_next_email_waits_for_tomorrow(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=("ada@beaconli.com", "ada@beaconli.co"))
    rep, one, _ = await scene(db_session, rep=rep)
    _, two, _ = await scene(db_session, rep=rep, first="Sam")
    await outreach_domains(db_session, rep, alias_mailbox_cap=1)
    first, second = await approved(db_session, rep, one, moment()), await approved(db_session, rep, two, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, first), await fresh(db_session, second)
    assert len(gmail.sent) == 1 and {first.status, second.status} == {"sent", "approved"}
    waiting = second if second.status == "approved" else first
    assert waiting.capacity_wait and waiting.scheduled_for >= moment().replace(hour=0) + timedelta(days=1)
    assert await capacity.daily_capacity(db_session, rep.user_id, await engine.settings(db_session), moment()) == 1
    # The rep's own mail from the main address is never outreach, so the sync never counts or holds it.
    own = MailMessage(id="own1", thread_id="tx", labels=["SENT"], headers={"from": "Ada <ada@beacon.li>", "to": "dana@acme.example"}, text="hi")
    assert await alias_sync.route(db_session, rep.user_id, own) is None


async def test_an_alias_ramps_from_its_warm_up_date_and_shares_the_mailbox_limit(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=())
    for address in ("ada@beaconli.com", "ada@beaconli.co"):
        await aliases.add(db_session, rep, gmail, address, moment())  # turned on today: waived today, so week 1
    conf = outreach_settings(await engine.settings(db_session))
    both = [await alias_of(db_session, rep, "ada@beaconli.com"), await alias_of(db_session, rep, "ada@beaconli.co")]
    assert [inbox_limits.cap_today(alias, conf, moment()) for alias in both] == [conf["ramp_week_1"]] * 2
    both[0].warmup_started_at = moment() - timedelta(days=60)  # an admin set the date it was really warmed
    assert inbox_limits.cap_today(both[0], conf, moment()) == conf["inbox_cap"]
    assert await capacity.daily_capacity(db_session, rep.user_id, conf, moment()) == min(conf["inbox_cap"] + conf["ramp_week_1"], conf["alias_mailbox_cap"])
    today = inbox_limits.today_of(conf, moment())
    both[1].sent_today, both[1].counted_on = conf["alias_mailbox_cap"] - 10, today  # its sibling used most of the mailbox's day
    assert inbox_limits.room_with_mailbox(both[0], both, conf, moment(), today) == 10


# 49.5 Replies, sent mail and bounces


async def sent_from_alias(session, gmail: AliasGmail):
    rep = await alias_rep(session, gmail)
    rep, contact, enrollment = await scene(session, [new_step(), reply_step()], rep=rep)
    draft = await approved(session, rep, contact, moment())
    await tick(session, gmail, moment())
    await fresh(session, draft)
    return rep, contact, enrollment, draft, await alias_of(session, rep)


async def test_a_reply_to_the_alias_is_matched_through_the_main_mailbox_with_no_watch_of_its_own(db_session, gmail):
    rep, contact, enrollment, draft, alias = await sent_from_alias(db_session, gmail)
    reply = MailMessage(id="r1", thread_id=draft.gmail_thread_id, labels=["INBOX"], headers={"from": "Dana <dana.x@other.example>", "to": "ada@beaconli.com", "subject": "Re: Quick question", "message-id": "<r1@x>"}, text="Tell me more")
    assert await alias_sync.from_main_mailbox(db_session, rep.user_id, reply, moment(hour=15))
    row = (await db_session.execute(text("select metadata from activities where contact_id = :c and email_message_id = '<r1@x>'"), {"c": contact})).one()
    assert row.metadata["event"] == "reply_received" and row.metadata["inbox_id"] == str(alias.id)
    assert (await fresh(db_session, enrollment)).status == "stopped"
    # The outreach inboxes' own reader never touches an alias, so it never asks Google for a token it hasn't got.
    assert (await inbox_sync.run_sync(sessions_of(db_session), gmail, moment(hour=16)))["inboxes"] == 0
    assert (await alias_of(db_session, rep)).sent_7d == 1  # Its week's counts are still kept there.


async def test_a_reply_is_matched_by_to_or_delivered_to_then_by_sender(db_session, gmail):
    rep, contact, enrollment, draft, alias = await sent_from_alias(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact)).email
    to_alias = MailMessage(id="r2", thread_id="new-thread", labels=["INBOX"], headers={"from": "x@unknown.example", "delivered-to": "ada@beaconli.com"}, text="?")
    assert (await alias_sync.route(db_session, rep.user_id, to_alias)).id == alias.id
    by_sender = MailMessage(id="r3", thread_id="another", labels=["INBOX"], headers={"from": f"Dana <{address}>", "to": "ada@beacon.li"}, text="hello")
    assert (await alias_sync.route(db_session, rep.user_id, by_sender)).id == alias.id
    stranger = MailMessage(id="r4", thread_id="t9", labels=["INBOX"], headers={"from": "who@else.example", "to": "ada@beacon.li"}, text="hi")
    assert await alias_sync.route(db_session, rep.user_id, stranger) is None


async def test_a_manual_send_from_the_alias_counts_for_that_identity(db_session, gmail):
    rep, contact, _, _, alias = await sent_from_alias(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact)).email
    manual = MailMessage(id="m1", thread_id="tm", labels=["SENT"], headers={"from": "Ada <ada@beaconli.com>", "to": address, "subject": "One more thing", "message-id": "<m1@x>"}, text="Sent by hand")
    assert await alias_sync.from_main_mailbox(db_session, rep.user_id, manual, moment(hour=15))
    alias = await alias_of(db_session, rep)
    assert alias.sent_today_manual == 1 and alias.sent_today == 1
    # The CRM's own send, seen in the main mailbox's Sent, isn't counted again.
    ours = MailMessage(id="g1", thread_id="t1", labels=["SENT"], headers={"from": "ada@beaconli.com", "to": address}, text="")
    assert await alias_sync.from_main_mailbox(db_session, rep.user_id, ours, moment(hour=15))
    assert (await alias_of(db_session, rep)).sent_today_manual == 1


async def test_a_bounce_is_the_alias_s_and_its_pause_never_touches_the_main_mailbox_or_other_identities(db_session, gmail, monkeypatch):
    monkeypatch.setattr(inbox_health, "HEALTH_MIN_SENDS", 1)  # One send is enough to judge, here.
    rep, contact, _, draft, alias = await sent_from_alias(db_session, gmail)
    other = await make_inbox(db_session, rep, "ada.box@beaconli.co")
    bounce = MailMessage(id="b1", thread_id=draft.gmail_thread_id, labels=["INBOX"], headers={"from": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "subject": "Delivery Status Notification (Failure)"}, text="From: ada@beaconli.com\nAddress not found")
    assert await alias_sync.from_main_mailbox(db_session, rep.user_id, bounce, moment(hour=15))
    await fresh(db_session, draft)
    alias = await alias_of(db_session, rep)
    assert draft.bounced_at is not None and alias.bounces_7d == 1 and alias.status == "paused" and "bounces" in alias.paused_reason
    assert (await alias_of(db_session, rep, other.email)).status == "active"
    assert (await main_mailbox.of(db_session, rep.user_id)).healthy
    # Without the thread, the bounced message's own From says whose it was.
    loose = MailMessage(id="b2", thread_id="elsewhere", labels=["INBOX"], headers={"from": "mailer-daemon@googlemail.com", "subject": "Undeliverable"}, text="Original message\nFrom: Ada <ada@beaconli.com>")
    assert (await alias_sync.route(db_session, rep.user_id, loose)).id == alias.id


# 49.6 Review & send


async def test_the_from_is_chosen_by_rotation_and_a_rep_overrides_it_for_the_card_and_later_emails(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=("ada@beaconli.com", "ada@beaconli.co"))
    rep, contact, enrollment = await scene(db_session, [new_step(), new_step(wait=1)], rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    card = await page.card_of(db_session, draft.id)
    assert card.sending_from.email in ("ada@beaconli.com", "ada@beaconli.co") and card.sending_from.inbox_id is not None
    assert {choice.email for choice in card.from_choices} == {"ada@beaconli.com", "ada@beaconli.co"} and all(choice.left_today > 0 for choice in card.from_choices)
    other = next(choice for choice in card.from_choices if choice.inbox_id != card.sending_from.inbox_id)
    later = _d(id=uuid.uuid4(), enrollment_id=enrollment.id, contact_id=contact, channel="email", thread="new", subject="Later", body="Later, Dana", status="draft")
    db_session.add(later)
    await db_session.flush()
    changed = await from_choice.choose(db_session, rep, draft.id, other.inbox_id, moment())
    assert changed.sending_from.inbox_id == other.inbox_id and (await fresh(db_session, later)).chosen_inbox_id == other.inbox_id
    await tick(db_session, gmail, moment())
    assert (await fresh(db_session, draft)).outreach_inbox_id == other.inbox_id and gmail.sent[0]["message"]["From"].endswith(f"<{other.email}>")
    # They've heard from it now, so it's settled: no drop-down, and no changing it.
    assert (await page.card_of(db_session, later.id)).from_choices == []
    with pytest.raises(Unprocessable, match="already heard from"):
        await from_choice.choose(db_session, rep, later.id, card.sending_from.inbox_id, moment())


async def test_one_identity_shows_the_address_without_a_drop_down(db_session, gmail):
    rep = await alias_rep(db_session, gmail)
    rep, contact, _ = await scene(db_session, rep=rep)
    card = await page.card_of(db_session, (await approved(db_session, rep, contact, moment())).id)
    assert card.sending_from.email == "ada@beaconli.com" and card.from_choices == []


async def test_send_manually_opens_the_main_gmail_with_the_alias_chosen(db_session, gmail):
    rep = await alias_rep(db_session, gmail)
    rep, one, _ = await scene(db_session, rep=rep)
    _, two, _ = await scene(db_session, rep=rep, first="Sam")
    await outreach_domains(db_session, rep, inbox_cap=1, ramp_week_1=1, ramp_week_2=1)
    await approved(db_session, rep, one, moment())
    await tick(db_session, gmail, moment())
    waiting = await approved(db_session, rep, two, moment())
    await tick(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, waiting)).capacity_wait
    url = urlparse((await actions.send_manually(db_session, rep, waiting.id, moment(hour=15))).url)
    assert url.path == "/mail/u/ada%40beacon.li/" and parse_qs(url.query)["from"] == ["ada@beaconli.com"]


async def test_the_alias_signature_refreshes_and_test_mail_goes_through_the_main_mailbox(db_session, gmail, monkeypatch):
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example,@beacon.li")
    rep = await alias_rep(db_session, gmail)
    alias = await alias_of(db_session, rep)
    sent = await inboxes.send_test(db_session, rep, gmail, alias.id, moment())
    assert sent.sent_from == "ada@beaconli.com" and gmail.tokens == ["main-access"] and gmail.sent[0]["message"]["From"] == "Ada at Beacon <ada@beaconli.com>"
    await inboxes.refresh_signature(db_session, rep, gmail, alias.id, moment())
    assert (await alias_of(db_session, rep)).status == "active"
