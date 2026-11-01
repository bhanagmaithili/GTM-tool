"""A test prospect: a beacon.li address tagged +testprospect, +testprospect2 or +tp1 counts as outside everywhere, and everyone else at beacon.li stays ours."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.clients.gmail_inbox import EmailMessage
from app.clients.google_calendar import CalendarEvent
from app.models.user import User
from app.repositories.deal import DealRepository
from app.services import ai_task_emitter, calendar_sync, deal_linker, internal_domains, mailbox_capture, meeting_relink, metric_definitions, personal_email_sync, prospect_hygiene, task_signals
from app.tasks import ae_meeting_reminder
from gtm.modules.dealcycle import calendar as deal_calendar, meetings as deal_meetings, notes, replies
from gtm.modules.deals.models import DealRecord
from gtm.modules.engagement import rules
from gtm.modules.intake import service as intake
from gtm.modules.intake.schemas import LeadIn
from gtm.modules.mailboxes.service import normalized
from gtm.modules.meetings import autoheld, recordings, repo as meetings_repo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import domain_mismatch
from gtm.modules.reports import mail as report_mail
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.domains import could_play_a_prospect, is_internal_address, is_ours, is_test_prospect, mailbox_of, reply_sender, tagged_address_for
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import add_activity, link_stakeholder, make_account, make_prospect, make_user
from tests.gtm.test_gtm_deal_cycle import NOW, _meeting_row, scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail, moment, reachable, read_mail, sent_scene, workspace_in_utc  # noqa: F401

TESTER = "tester+testprospect@beacon.li"
INTERNAL = {"beacon.li"}


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


@pytest.mark.parametrize("address", [TESTER, "Tester <tester+testprospect@beacon.li>", "TESTER+TESTPROSPECT@BEACON.LI", "tester+testprospect1@beacon.li", "tester+testprospect25@beacon.li", "tester+tp1@beacon.li", "tester+TP12@beacon.li"])
def test_these_count_as_test_prospects(address):
    assert is_test_prospect(address)
    assert not is_ours(address) and not is_internal_address(address, INTERNAL)
    assert mailbox_of(address) == "tester@beacon.li"


@pytest.mark.parametrize("address", ["tester@beacon.li", "tester+other@beacon.li", "tester+tp@beacon.li", "tester+testprospects@beacon.li", "tester+tp1x@beacon.li", "tester+testprospect@beaconli.com", "tester+tp1@beaconai.co", "tester+testprospect@acme.com", "+testprospect@beacon.li", "tester+a+tp1@beacon.li", "", None])
def test_these_dont(address):
    assert not is_test_prospect(address)
    assert mailbox_of(address) is None


def test_everyone_else_at_beacon_stays_ours():
    assert is_ours("tester@beacon.li") and is_internal_address("tester@beacon.li", INTERNAL)
    assert is_ours("tester+other@beacon.li") and is_internal_address("tester+other@beacon.li", INTERNAL)
    assert is_ours("tester@beaconli.com") and is_ours("tester@beaconli.co")
    assert not is_internal_address("buyer@acme.com", INTERNAL) and not is_ours("buyer@acme.com")


def test_beaconai_is_already_outside_with_no_exception():
    assert not is_ours("tester@beaconai.co") and not is_internal_address("tester@beaconai.co", INTERNAL)
    assert not personal_email_sync._is_internal_address("tester@beaconai.co", "beacon.li")


def test_an_untagged_answer_is_put_back_on_the_address_it_answers():
    assert reply_sender("tester@beacon.li", TESTER) == TESTER
    assert reply_sender(" Tester@Beacon.li ", "tester+tp2@beacon.li") == "tester+tp2@beacon.li"
    assert reply_sender("someone@beacon.li", TESTER) == "someone@beacon.li"
    assert reply_sender("dana@acme.example", "dana@acme.example") == "dana@acme.example"
    assert tagged_address_for(f"rep@beacon.li, Tester <{TESTER}>", "tester@beacon.li") == TESTER
    assert tagged_address_for("rep@beacon.li, someone+tp1@beacon.li", "tester@beacon.li") is None
    assert could_play_a_prospect("tester@beacon.li") and not could_play_a_prospect(TESTER) and not could_play_a_prospect("dana@acme.example")


# Each place that decides who's ours.


def _mail_row(sender, to, **meta):
    return SimpleNamespace(metadata=meta, source="personal_email_sync", email_from=sender, email_to=to, email_cc=None, email_bcc=None, created_at=NOW, contact_id=None, id=uuid.uuid4(), created_by_id=None)


def test_engagement_reads_them_as_the_client_and_mail_to_them_as_ours():
    assert rules._email(_mail_row(TESTER, "rep@beacon.li"))[0].side == "client"
    assert rules._email(_mail_row("rep@beacon.li", TESTER))[0].side == "rep"
    assert rules._email(_mail_row("rep@beacon.li", "other@beacon.li")) == []


def test_meeting_attendees_recordings_and_autoheld():
    row = SimpleNamespace(attendees=[{"email": TESTER, "name": "Test Prospect"}, {"email": "rep@beacon.li", "name": "Rep"}])
    people = meetings_repo.attendees_of(row, INTERNAL, {})
    assert [(person.email, person.internal) for person in people] == [(TESTER, False), ("rep@beacon.li", True)]
    assert recordings.theirs(row, INTERNAL) == {TESTER}
    assert autoheld._ours("rep@beacon.li", INTERNAL) and not autoheld._ours(TESTER, INTERNAL)


def test_internal_attendee_rules_for_meetings():
    attendees = [{"email": TESTER}, {"email": "rep@beacon.li"}]
    assert internal_domains.external_attendees(attendees, INTERNAL) == [{"email": TESTER}]
    assert not internal_domains.is_internal_only(attendees, INTERNAL)
    assert internal_domains.is_internal_only([{"email": "rep@beacon.li"}, {"email": "tester@beacon.li"}], INTERNAL)


def test_a_calendar_invite_to_one_isnt_internal():
    assert not calendar_sync._is_internal_meeting([TESTER], "rep@beacon.li")
    assert calendar_sync._is_internal_meeting(["tester@beacon.li"], "rep@beacon.li")


def test_their_answer_to_an_invite_can_come_back_under_the_plain_mailbox():
    assert calendar_sync._response_of(TESTER, {TESTER: "accepted"}) == "accepted"
    assert calendar_sync._response_of(TESTER, {TESTER: "needsAction", "tester@beacon.li": "accepted"}) == "accepted"
    assert calendar_sync._response_of(TESTER, {"tester@beacon.li": "declined"}) == "declined"
    assert calendar_sync._response_of(TESTER, {TESTER: "needsAction"}) == "needsAction"
    assert calendar_sync._response_of("buyer@acme.com", {"buyer@acme.com": "needsAction", "tester@beacon.li": "accepted"}) == "needsAction"


def test_deal_stakeholders_the_reminder_and_the_deal_touch_rules():
    assert deal_linker._candidate_ok(TESTER, INTERNAL) and not deal_linker._candidate_ok("tester@beacon.li", INTERNAL)
    assert not ae_meeting_reminder._is_internal(TESTER) and ae_meeting_reminder._is_internal("rep@beacon.li")
    assert not DealRepository._is_internal_email(TESTER) and DealRepository._is_internal_email("rep@beacon.li")
    assert DealRepository._is_client_touch(SimpleNamespace(type="email", email_from=TESTER))
    assert not DealRepository._is_seller_touch(SimpleNamespace(type="email", email_from=TESTER, source="personal_email_sync"))
    assert DealRepository._is_seller_touch(SimpleNamespace(type="email", email_from="rep@beacon.li", source="personal_email_sync"))


def test_task_signals_read_them_as_the_buyer():
    activity = SimpleNamespace(type="email", email_from=TESTER, created_at=NOW)
    assert task_signals._email_domain(TESTER) == "" and task_signals._email_domain("rep@beacon.li") == "beacon.li"
    assert task_signals._has_external_email_after([activity], after=NOW - timedelta(hours=1), internal_domain="beacon.li")
    assert not task_signals._has_internal_email_after([activity], after=NOW - timedelta(hours=1), internal_domain="beacon.li")


def test_ai_tasks_dont_call_their_mail_internal():
    def flags(sender, to):
        return ai_task_emitter._activity_flags(SimpleNamespace(type="email", email_from=sender, email_to=to, email_cc=None, content="Hello", ai_summary=None, email_subject=None), INTERNAL)["internal_only"]

    assert not flags(TESTER, "rep@beacon.li") and not flags("rep@beacon.li", TESTER) and flags("rep@beacon.li", "other@beacon.li")


def test_prospect_hygiene_lets_them_through():
    assert not prospect_hygiene.is_system_email_address(TESTER) and prospect_hygiene.is_system_email_address("tester@beacon.li")
    assert prospect_hygiene.is_valid_prospect_candidate(first_name="TEST Tess", last_name="Prospect", email=TESTER, title="VP Professional Services", linkedin_url=None)
    assert prospect_hygiene.invalid_prospect_reason(first_name="TEST Tess", last_name="Prospect", email="tester+tp3@beacon.li", title="VP") is None


def test_activity_metrics_dont_count_them_as_a_rep():
    row = SimpleNamespace(source="personal_email_sync", external_source=None, event_metadata={"raw_email_from": TESTER}, email_from=TESTER, email_cc=None, email_bcc=None)
    assert metric_definitions.beacon_sender_local(TESTER) is None and metric_definitions.beacon_sender_local("rep@beacon.li") == "rep"
    assert metric_definitions.email_from_domain(row) == "" and metric_definitions.email_out_bucket(row) is None
    assert metric_definitions.sender_rep_id(TESTER, {"tester": uuid.uuid4()}) is None
    assert report_mail.ours(TESTER) is None and report_mail.ours("rep@beacon.li") == "rep"
    assert report_mail.bucket(SimpleNamespace(source="personal_email_sync", external_source=None, meta={"raw_email_from": TESTER}, email_from=TESTER, email_cc=None, email_bcc=None)) is None


def test_the_domain_mismatch_badge_stays_off():
    assert not domain_mismatch(TESTER, "acme.example", None)
    assert domain_mismatch("tester@beacon.li", "acme.example", None)


async def test_the_never_log_list_takes_one_and_refuses_a_teammate(db_session):
    assert await normalized(db_session, TESTER) == TESTER
    with pytest.raises(Unprocessable):
        await normalized(db_session, "tester@beacon.li")


async def test_a_lead_from_one_goes_to_the_inbox_and_a_teammate_is_kept_apart(db_session):
    result = await intake.receive(db_session, [LeadIn(email=TESTER, first_name="Tess", last_name="Prospect", company="Acme"), LeadIn(email="tester@beacon.li", first_name="Tess", last_name="Teammate", company="Beacon")])
    assert result.pending == 1 and result.tests == 1


# The deal cycle.


async def test_a_new_email_from_one_starts_a_deal_run_and_a_teammates_doesnt(db_session):
    ae, _, _, deal = await scene(db_session)
    started = NOW - timedelta(hours=1)
    await add_activity(db_session, deal_id=deal.id, type="email", email_from="tester@beacon.li", content="A teammate", created_at=NOW)
    assert await deal_meetings.scan_inbound(db_session, started, NOW) == 0
    await add_activity(db_session, deal_id=deal.id, type="email", email_from=TESTER, content="Theirs", created_at=NOW)
    assert await deal_meetings.scan_inbound(db_session, started, NOW) == 1
    assert ae is not None


async def test_an_invite_accepted_by_one_counts_and_they_become_a_contact(db_session):
    ae, _, company, deal = await scene(db_session)
    assert deal_meetings._accepted([{"email": TESTER, "response": "accepted"}, {"email": ae.email, "response": "accepted"}], {ae.email})
    assert not deal_meetings._accepted([{"email": TESTER, "response": "needsAction"}, {"email": ae.email, "response": "accepted"}], {ae.email})
    assert await replies.add_attendees(db_session, deal, [{"email": TESTER, "name": "Tess Prospect"}, {"email": ae.email, "name": "Ada"}], NOW) == 1
    contact = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == TESTER))
    assert contact is not None and contact.company_id == company


async def test_new_times_go_to_one_and_not_to_a_teammate(db_session):
    ae, _, _, _ = await scene(db_session)
    row = SimpleNamespace(attendees=[{"email": TESTER}, {"email": ae.email}])
    assert deal_calendar._their_emails(row, {ae.email}) == [TESTER]


async def test_a_notes_pass_adds_them_to_the_deal(db_session):
    ae, _, company, deal = await scene(db_session)
    meeting_id = await _meeting_row(db_session, title="Acme and Beacon", company_id=company, deal_id=deal.id, scheduled_at=NOW - timedelta(hours=2), ends_at=NOW - timedelta(hours=1), status="scheduled", attendees=[{"email": TESTER, "name": "Tess Prospect"}, {"email": ae.email, "name": "Ada"}], external_source="google_calendar", external_source_id="gcal:n1", created_at=NOW)
    await db_session.commit()
    state = SimpleNamespace(notes_state="waiting", notes_source=None, notes_text=None, notes_url=None, notes_found_at=None, meeting_id=meeting_id, is_first=False, ended_run_at=None)
    await notes.take(db_session, state, deal, "We talked about the pilot.", "pasted", None, NOW)
    assert await db_session.scalar(select(ProspectRecord.id).where(ProspectRecord.email == TESTER)) is not None


# The trap: Gmail delivers rakesh+testprospect@beacon.li to rakesh@beacon.li, and an ordinary reply comes back with no tag.


async def _test_contact(session, draft, contact_id, address=TESTER):
    contact = await session.get(ProspectRecord, contact_id)
    contact.email = address
    await session.flush()
    return contact


async def test_an_untagged_reply_in_the_thread_reaches_the_reply_agent_as_the_test_prospect(db_session, gmail, monkeypatch):
    from gtm.modules.outreach import replies as outreach_replies
    from gtm.modules.outreach.vocabulary import REPLY_SLOT
    from gtm.modules.prospect_runs import queueing
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    _, contact_id, enrollment, draft, _ = await sent_scene(db_session, gmail)
    await _test_contact(db_session, draft, contact_id)
    slot = await db_session.get(StudioJobSlotRecord, REPLY_SLOT)
    slot.studio_id, slot.enabled = "agent-reply", True
    await db_session.flush()
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)
    assert outreach_replies.REPLY_SLOT == REPLY_SLOT
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_="Tester <tester@beacon.li>", subject="Re: Quick question", message_id="<r1@x>", text_body="Tell me more")
    assert (await read_mail(db_session, gmail, moment(hour=15)))["failed"] == 0
    logged = (await db_session.execute(text("select email_from, contact_id, metadata from activities where email_message_id = '<r1@x>'"))).one()
    assert logged.email_from == TESTER and logged.contact_id == contact_id
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == REPLY_SLOT))
    assert run is not None and run.request["from"] == TESTER and run.request["contact_id"] == str(contact_id)
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).status == "paused"


async def test_an_untagged_reply_with_no_thread_still_finds_the_test_prospect_this_inbox_wrote_to(db_session, gmail):
    _, contact_id, enrollment, _, _ = await sent_scene(db_session, gmail)
    await _test_contact(db_session, None, contact_id, "tester+tp1@beacon.li")
    gmail.arrives("r2", thread_id="a-new-thread", from_="tester@beacon.li", subject="A separate email", message_id="<r2@x>", text_body="Saw your note")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await db_session.execute(text("select email_from from activities where email_message_id = '<r2@x>'"))).scalar() == "tester+tp1@beacon.li"
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).status == "stopped"


async def test_a_teammate_writing_to_an_outreach_inbox_touches_nothing(db_session, gmail):
    _, contact_id, enrollment, _, _ = await sent_scene(db_session, gmail)
    await _test_contact(db_session, None, contact_id)
    gmail.arrives("r3", thread_id="another", from_="someone@beacon.li", subject="Warm up", message_id="<r3@x>", text_body="Hi")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await db_session.execute(text("select count(*) from activities where email_message_id = '<r3@x>'"))).scalar() == 0
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).status == "active"


def _reply(**values) -> EmailMessage:
    return EmailMessage(**{"message_id": "<answer@x>", "gmail_id": "g-answer", "subject": "Re: Ahead of our call", "from_addr": "tester@beacon.li", "to_addrs": ["rep@beacon.li"], "body_text": "Happy to. See you then.", "date": "Tue, 03 Nov 2026 16:00:00 +0000", "thread_id": "t-rep", **values})


async def _rep_and_connection(session, name="rep"):
    rep_id = await make_user(session, role="sdr", name=name, email=f"{name}@beacon.li")
    return await session.get(User, rep_id), SimpleNamespace(id="c1", email_address=f"{name}@beacon.li", token_data={"token": "t"})


@pytest.fixture
def no_ai(monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    async def no_docs(body, token_data, **kwargs):
        return [], token_data

    monkeypatch.setattr(personal_email_sync, "fetch_google_doc_context", no_docs)
    monkeypatch.setattr(personal_email_sync, "_ai_classify_email", nothing)
    monkeypatch.setattr(personal_email_sync, "_generate_email_summary", nothing)
    monkeypatch.setattr(personal_email_sync, "refresh_system_tasks_for_entity", nothing)


async def test_the_reps_mailbox_logs_an_untagged_answer_as_their_reply_and_the_deal_cycle_reads_it(db_session, no_ai):
    ae, _, company, deal = await scene(db_session)
    contact = await make_prospect(db_session, company, email=TESTER)
    await link_stakeholder(db_session, deal.id, contact)
    rep, connection = await _rep_and_connection(db_session)
    await add_activity(db_session, deal_id=deal.id, contact_id=contact, type="email", source="deal_cycle", email_message_id="<ours@x>", email_from="rep@beacon.li", email_to=TESTER, content="Ahead of our call", created_at=NOW - timedelta(hours=2))
    await db_session.commit()

    stats = await personal_email_sync.process_personal_emails(db_session, [_reply(in_reply_to="<ours@x>", references=["<ours@x>"])], connection, rep)

    assert stats["activities_created"] == 1 and stats["emails_failed"] == 0
    row = (await db_session.execute(text("select email_from, contact_id, deal_id, metadata from activities where email_message_id = '<answer@x>'"))).one()
    assert row.email_from == TESTER and row.contact_id == contact and row.deal_id == deal.id
    assert row.metadata["event_type"] == "reply_received" and row.metadata["raw_email_from"] == TESTER
    assert rules._email(SimpleNamespace(metadata=row.metadata, source="personal_email_sync", email_from=row.email_from, email_to="rep@beacon.li", email_cc=None, email_bcc=None, created_at=NOW, contact_id=contact, id=uuid.uuid4(), created_by_id=None))[0].side == "client"
    assert await deal_meetings.scan_inbound(db_session, NOW - timedelta(hours=1), datetime.utcnow()) == 1


async def test_the_same_mailbox_finds_it_by_gmails_thread_when_the_sent_copy_has_no_message_id_yet(db_session, no_ai):
    ae, _, company, deal = await scene(db_session)
    contact = await make_prospect(db_session, company, email="tester+testprospect2@beacon.li")
    await link_stakeholder(db_session, deal.id, contact)
    rep, connection = await _rep_and_connection(db_session)
    await add_activity(db_session, deal_id=deal.id, contact_id=contact, type="email", source="deal_cycle", email_message_id="g-sent", email_from="rep@beacon.li", email_to="tester+testprospect2@beacon.li", content="Ahead of our call", created_at=NOW - timedelta(hours=2), metadata={"gmail_thread_id": "t-rep", "synced_by_email": "rep@beacon.li"})
    await db_session.commit()
    msg = _reply(in_reply_to="<not-logged-yet@x>", references=["<not-logged-yet@x>"])
    assert await mailbox_capture.tag_test_prospect_reply(db_session, msg, "rep@beacon.li")
    assert msg.from_addr == "tester+testprospect2@beacon.li"
    # Another mailbox has its own thread ids, so the same id means nothing there.
    other = _reply(in_reply_to="<not-logged-yet@x>", references=[])
    assert not await mailbox_capture.tag_test_prospect_reply(db_session, other, "someone@beacon.li")
    assert other.from_addr == "tester@beacon.li"


async def test_what_that_person_sends_on_any_other_thread_is_their_own(db_session, no_ai):
    ae, _, company, deal = await scene(db_session)
    contact = await make_prospect(db_session, company, email=TESTER)
    rep, connection = await _rep_and_connection(db_session)
    await add_activity(db_session, deal_id=deal.id, contact_id=contact, type="email", email_message_id="<real@x>", email_from="rep@beacon.li", email_to="buyer@acme.example", content="A real thread", created_at=NOW - timedelta(hours=2))
    await db_session.commit()
    msg = _reply(in_reply_to="<real@x>", references=["<real@x>"])
    assert not await mailbox_capture.tag_test_prospect_reply(db_session, msg, "rep@beacon.li")
    assert msg.from_addr == "tester@beacon.li"
    await personal_email_sync.process_personal_emails(db_session, [msg], connection, rep)
    assert (await db_session.execute(text("select count(*) from activities where email_message_id = '<answer@x>' and email_from = :t"), {"t": TESTER})).scalar() == 0


async def test_the_sent_copy_of_mail_to_one_is_logged_on_the_contact(db_session, no_ai):
    ae, _, company, deal = await scene(db_session)
    contact = await make_prospect(db_session, company, email=TESTER)
    await link_stakeholder(db_session, deal.id, contact)
    rep, connection = await _rep_and_connection(db_session)
    await db_session.commit()
    sent = _reply(message_id="<sent@x>", gmail_id="g-sent2", from_addr="rep@beacon.li", to_addrs=[TESTER], labels=["SENT"], subject="Ahead of our call")
    stats = await personal_email_sync.process_personal_emails(db_session, [sent], connection, rep)
    assert stats["activities_created"] == 1
    row = (await db_session.execute(text("select contact_id, deal_id, email_from from activities where email_message_id = '<sent@x>'"))).one()
    assert row.contact_id == contact and row.deal_id == deal.id and row.email_from == "rep@beacon.li"
    assert personal_email_sync._is_internal_address("rep@beacon.li", "beacon.li") and not personal_email_sync._is_internal_address(TESTER, "beacon.li")


# The calendar.


def _event(**values) -> CalendarEvent:
    start = NOW + timedelta(days=2)
    return CalendarEvent(**{"event_id": f"e{uuid.uuid4().hex[:6]}", "title": "Project check-in", "start_dt": start, "end_dt": start + timedelta(hours=1), **values})


async def test_an_invite_to_one_lands_on_their_account_and_deal_even_with_a_beacon_account_in_the_crm(db_session):
    ae, _, company, deal = await scene(db_session)
    await make_account(db_session, name="Beacon", domain="beacon.li")
    contact = await make_prospect(db_session, company, email=TESTER)
    await link_stakeholder(db_session, deal.id, contact)
    await db_session.commit()
    event = _event(attendee_emails=[TESTER, "tester@beacon.li"], responses={TESTER: "needsAction", "tester@beacon.li": "accepted"})
    stats = await calendar_sync.sync_calendar_events(db_session, [event], ae.email, owner_user_id=ae.user_id)
    assert stats["skipped"] == 0
    row = (await db_session.execute(text("select company_id, deal_id, is_internal, attendees from meetings where external_source_id = :s"), {"s": f"gcal:{event.event_id}"})).one()
    assert row.company_id == company and row.deal_id == deal.id and row.is_internal is False
    assert [(item["email"], item["response"], item["matched"]) for item in row.attendees] == [(TESTER, "accepted", True)]
    assert await db_session.scalar(select(DealRecord.stakeholder_count).where(DealRecord.id == deal.id)) is not None


async def test_an_invite_to_only_a_teammate_stays_internal(db_session):
    ae, _, _, _ = await scene(db_session)
    event = _event(attendee_emails=["tester@beacon.li"])
    stats = await calendar_sync.sync_calendar_events(db_session, [event], ae.email, owner_user_id=ae.user_id)
    assert stats["skipped"] == 1


async def test_relinking_ignores_a_beacon_account_for_a_test_address(db_session):
    _, _, company, deal = await scene(db_session)
    await make_account(db_session, name="Beacon", domain="beacon.li")
    contact = await make_prospect(db_session, company, email=TESTER)
    await link_stakeholder(db_session, deal.id, contact)
    await db_session.commit()
    found, found_deal, contacts = await meeting_relink._resolve_link(db_session, SimpleNamespace(attendees=[{"email": TESTER}]))
    assert found is not None and found.id == company and found_deal is not None and found_deal.id == deal.id and contact in contacts
