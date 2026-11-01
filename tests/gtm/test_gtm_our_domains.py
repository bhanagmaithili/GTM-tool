"""beaconai.co is one of Beacon's own outreach domains: a rep's mail from it is our side of the conversation, and a real buyer's mail stays theirs."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.clients.gmail_inbox import EmailMessage
from app.repositories.deal import DealRepository
from app.services import ai_task_emitter, calendar_sync, metric_definitions, personal_email_sync, task_signals
from app.services.zippy_tagging import BEACON_SENDING_DOMAINS
from gtm.modules.engagement import rules
from gtm.modules.outreach import inboxes
from gtm.modules.reports import mail as report_mail
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.domains import OUR_DOMAINS, is_ours, is_test_prospect
from tests.gtm.test_gtm_outreach_sending import FakeGmail, _store, inboxes_of, moment, reachable, rep_actor, workspace_in_utc  # noqa: F401

NOW = datetime(2026, 11, 3, 16, 0)
REP = "rep@beaconai.co"
BUYER = "buyer@acme.example"


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


def test_every_list_of_ours_has_it():
    assert "beaconai.co" in OUR_DOMAINS and "beaconai.co" in BEACON_SENDING_DOMAINS
    assert "beaconai.co" in report_mail.SENDING_DOMAINS and "beaconai.co" in report_mail.INSTANTLY_DOMAINS and "beaconai.co" in metric_definitions.INSTANTLY_DOMAINS
    assert is_ours(REP) and not is_ours(BUYER)


def test_it_isnt_a_way_to_play_a_prospect():
    assert not is_test_prospect("rep+tp1@beaconai.co") and is_ours("rep+tp1@beaconai.co")


def _mail_row(sender, to):
    return SimpleNamespace(metadata={}, source="personal_email_sync", email_from=sender, email_to=to, email_cc=None, email_bcc=None, created_at=NOW, contact_id=None, id=uuid.uuid4(), created_by_id=None)


def test_engagement_reads_a_rep_on_it_as_us():
    assert rules._email(_mail_row(REP, BUYER))[0].side == "rep"
    assert rules._email(_mail_row(BUYER, REP))[0].side == "client"
    assert rules._email(_mail_row(REP, "other@beacon.li")) == []


def test_the_mailbox_sync_reads_a_rep_on_it_as_us():
    assert personal_email_sync._is_internal_address(REP, "beacon.li")
    assert personal_email_sync._normalize_beacon_sender(REP) == "rep@beacon.li"
    assert not personal_email_sync._is_internal_address(BUYER, "beacon.li")


def test_it_counts_for_the_rep_in_metrics_and_reports():
    rep_id = uuid.uuid4()
    index = metric_definitions.build_sender_index([SimpleNamespace(id=rep_id, email="rep@beacon.li")], [])
    assert metric_definitions.beacon_sender_local(REP) == "rep" and metric_definitions.sender_rep_id(REP, index) == rep_id
    assert metric_definitions.email_out_bucket(SimpleNamespace(source="personal_email_sync", external_source=None, event_metadata={}, email_from=REP, email_cc=None, email_bcc=None)) == "manual"
    assert metric_definitions.email_out_bucket(SimpleNamespace(source="campaign", external_source=None, event_metadata={}, email_from=REP, email_cc=None, email_bcc=None)) == "instantly"
    assert report_mail.ours(REP) == "rep"
    assert report_mail.bucket(SimpleNamespace(source="campaign", external_source=None, meta={}, email_from=REP, email_cc=None, email_bcc=None)) == "instantly"
    assert report_mail.bucket(SimpleNamespace(source="personal_email_sync", external_source=None, meta={}, email_from=REP, email_cc=None, email_bcc=None)) == "manual"


def test_deal_touches_read_a_rep_on_it_as_the_seller():
    assert DealRepository._is_internal_email(REP) and DealRepository._is_internal_email("rep@beaconli.com")
    assert DealRepository._is_seller_touch(SimpleNamespace(type="email", email_from=REP, source="personal_email_sync"))
    assert not DealRepository._is_client_touch(SimpleNamespace(type="email", email_from=REP))
    assert DealRepository._is_client_touch(SimpleNamespace(type="email", email_from=BUYER))


def test_task_signals_read_a_rep_on_it_as_us():
    ours = SimpleNamespace(type="email", email_from=REP, created_at=NOW)
    theirs = SimpleNamespace(type="email", email_from=BUYER, created_at=NOW)
    since = NOW - timedelta(hours=1)
    assert task_signals._email_domain(REP) == task_signals._email_domain("zippy@beacon.li")
    assert task_signals._has_internal_email_after([ours], after=since, internal_domain="beacon.li")
    assert not task_signals._has_external_email_after([ours], after=since, internal_domain="beacon.li")
    assert task_signals._has_external_email_after([theirs], after=since, internal_domain="beacon.li")


def test_ai_tasks_call_mail_between_our_domains_internal():
    def flags(sender, to):
        return ai_task_emitter._activity_flags(SimpleNamespace(type="email", email_from=sender, email_to=to, email_cc=None, content="Hello", ai_summary=None, email_subject=None), ai_task_emitter._internal_domains())["internal_only"]

    assert flags(REP, "other@beacon.li") and not flags(REP, BUYER) and not flags(BUYER, REP)


def test_a_calendar_invite_with_only_our_domains_is_internal():
    assert calendar_sync._is_internal_meeting([REP, "other@beaconli.com"], "me@beacon.li")
    assert not calendar_sync._is_internal_meeting([REP, BUYER], "me@beacon.li")
    assert calendar_sync._is_outside(BUYER, "me@beacon.li") and not calendar_sync._is_outside(REP, "me@beacon.li")


async def test_an_inbox_on_it_connects_once_its_listed_and_not_before(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    gmail.address = "ada@beaconai.co"
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["beaconli.com"]}})
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=domain" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    assert await inboxes_of(db_session, rep) == []
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["beaconli.com", "beaconai.co"]}})
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=connected" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    inbox, = await inboxes_of(db_session, rep)
    assert inbox.domain == "beaconai.co" and inbox.email == "ada@beaconai.co"


async def test_the_mailbox_sync_doesnt_log_mail_between_our_domains(db_session, monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(personal_email_sync, "_ai_classify_email", nothing)
    monkeypatch.setattr(personal_email_sync, "_generate_email_summary", nothing)
    from tests.gtm.factories import make_user
    from app.models.user import User

    rep_id = await make_user(db_session, role="sdr", name="Rep", email="rep@beacon.li")
    rep = await db_session.get(User, rep_id)
    msg = EmailMessage(message_id="<x@x>", gmail_id="g1", subject="Rotation check", from_addr=REP, to_addrs=["rep@beacon.li"], body_text="Hello", date="Tue, 03 Nov 2026 16:00:00 +0000", thread_id="t1")
    stats = await personal_email_sync.process_personal_emails(db_session, [msg], SimpleNamespace(id="c1", email_address="rep@beacon.li", token_data={"token": "t"}), rep)
    assert stats["activities_created"] == 0 and stats["emails_failed"] == 0
