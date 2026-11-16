# ruff: noqa: F811
"""Event finance approvals, phase 3c: emailed replies to an approval request captured as notes (OFF).

No mailbox is ever read and nothing is ever sent here: the reader is a fake that records its calls, and the Gmail reader is tested against a fake Gmail."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from gtm.integrations.gmail import MailMessage
from gtm.modules.events import approval_email, approval_reply, approval_reply_text as text_of, config
from gtm.modules.events.approval_reply_reader import GmailReplyReader
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalRecord
from gtm.modules.notifications.models import NotificationSendRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_approval_request import BASE, activity, sends, two_approvers
from tests.gtm.test_gtm_events_finance_role import NOW, actor_of, event_with_request, full, person  # noqa: F401  (full is a fixture)

QUOTED = "On Mon, 16 Nov 2026 at 10:00, Beacon CRM <crm@beacon.test> wrote:\n> Approval needed: Example Summit\n> Reference: {ref}\n"


class FakeReader:
    def __init__(self, messages=()):
        self.messages, self.calls = list(messages), 0

    async def recent(self):
        self.calls += 1
        return self.messages


def mail(row, sender, body, *, id="m1", subject=None, labels=("INBOX",), headers=None, quoted=True):
    ref = approval_email.reference(row.id)
    return MailMessage(id=id, thread_id="t1", labels=list(labels), headers={"from": sender, "subject": subject if subject is not None else f"Re: Approval needed: Example Summit {ref}", **(headers or {})}, text=body + ("\n\n" + QUOTED.format(ref=ref) if quoted else ""))


async def setup(db_session, *, email=True, capture=True):
    satish, rakesh, raghav = await two_approvers(db_session, enabled=email)
    await config.save(db_session, rakesh, approval_chain=None, tasks_enabled=None, now=NOW, approval_email_reply_capture_enabled=capture)
    asker = await make_user(db_session, role="marketing", name="Mia Marketing", email="mia@beacon.test")
    event, row = await event_with_request(db_session, chain=[satish, rakesh], asked_by=asker)
    return row, satish, rakesh, raghav, asker


# ---- cleaning, matching: pure ----

def test_clean_reply_keeps_only_the_new_text():
    raw = "Looks fine, go ahead.\nThanks\n\nOn Mon, 16 Nov 2026 at 10:00, Beacon CRM <crm@beacon.test>\nwrote:\n> old text\n> more\n"
    assert text_of.clean_reply(raw) == "Looks fine, go ahead.\nThanks"
    assert text_of.clean_reply("Ok\n-- \nSatish\nFinance\n") == "Ok"
    assert text_of.clean_reply("Hello\n> quoted\nWorld") == "Hello\nWorld"
    assert text_of.clean_reply("Fine\n\n-----Original Message-----\nFrom: a\n") == "Fine"
    assert text_of.clean_reply("Fine\nFrom: Ada\nSent: Monday\nTo: x\nold") == "Fine"
    assert text_of.clean_reply("Sent from my iPhone") == ""
    assert text_of.clean_reply("<div>Hi<br>there</div>") == "Hi there"


def test_clean_reply_drops_file_links_and_the_reference_and_caps_the_length():
    out = text_of.clean_reply("See https://drive.google.com/file/d/abc/view and https://x.test/q.pdf and [Approval #0a1b2c3d] ok")
    assert "drive.google" not in out and ".pdf" not in out and "[Approval" not in out and out.count("[file link removed]") == 2
    long = text_of.clean_reply("a" * 9000)
    assert len(long) == text_of.MAX_CHARS and long.endswith("…")


def test_the_token_is_exact():
    assert text_of.token_in("Re: Approval needed [Approval #0a1b2c3d]") == "0a1b2c3d"
    for similar in ("Re: Approval needed: Example Summit", "Approval #0a1b2c3d", "[Approval 0a1b2c3d]", "[approval #0a1b2c3d]", "[Approval #0a1b2c3]", "[Approval #0A1B2C3D]"):
        assert text_of.token_in(similar) is None
    assert text_of.looks_like_decision("Yes, fine") and text_of.looks_like_decision("approved") and text_of.looks_like_decision("No.") and text_of.looks_like_decision("OK go")
    assert not text_of.looks_like_decision("Nothing to add") and not text_of.looks_like_decision("Notes: yes")


# ---- the switch ----

def test_the_setting_defaults_off_and_needs_both_switches():
    from gtm.modules.events import vocabulary as v

    assert v.SETTINGS_DEFAULTS["approval_email_reply_capture_enabled"] is False
    assert approval_reply.switch_on({"approval_email_enabled": True, "approval_email_reply_capture_enabled": True})
    assert not approval_reply.switch_on({"approval_email_enabled": False, "approval_email_reply_capture_enabled": True})
    assert not approval_reply.switch_on({"approval_email_enabled": True, "approval_email_reply_capture_enabled": False})


@pytest.mark.parametrize(("email", "capture"), [(True, False), (False, True), (False, False)])
async def test_with_the_switch_off_nothing_is_read_and_nothing_is_written(db_session, email, capture):
    row, satish, *_ = await setup(db_session, email=email, capture=capture)
    reader = FakeReader([mail(row, "satish@beacon.test", "Fine")])
    result = await approval_reply.capture_replies(db_session, reader, NOW)
    assert reader.calls == 0 and result.read == 0 and result.captured == 0 and result.switch_on is False
    assert await activity(db_session, row, "email_reply") == []


async def test_the_default_config_is_off_through_the_api(full, db_session):
    admin, token = await person(db_session, "admin")
    assert (await full.get("/api/v2/events/config", headers=token)).json()["approval_email_reply_capture_enabled"] is False
    changed = await full.put("/api/v2/events/config", json={"approval_email_reply_capture_enabled": True}, headers=token)
    assert changed.status_code == 200 and changed.json()["approval_email_reply_capture_enabled"] is True
    mia, mia_token = await person(db_session, "marketing")
    assert (await full.put("/api/v2/events/config", json={"approval_email_reply_capture_enabled": False}, headers=mia_token)).status_code == 403


# ---- capturing ----

async def test_a_reply_from_an_approver_becomes_one_history_line_once(full, db_session):
    row, satish, rakesh, raghav, asker = await setup(db_session)
    reader = FakeReader([mail(row, "Satish <satish@beacon.test>", "Quote looks right to me.\nThanks, Satish")])
    first = await approval_reply.capture_replies(db_session, reader, NOW)
    assert (first.read, first.captured) == (1, 1) and reader.calls == 1
    again = await approval_reply.capture_replies(db_session, reader, NOW)
    assert again.captured == 0 and again.ignored["already_captured"] == 1
    lines = await activity(db_session, row, "email_reply")
    assert len(lines) == 1 and lines[0].by_id == satish and lines[0].text == "Quote looks right to me.\nThanks, Satish" and lines[0].ref == {"message_id": "m1", "thread_id": "t1"} and lines[0].workspace == "sales"
    assert "wrote:" not in lines[0].text and "Reference" not in lines[0].text
    _, token = await person(db_session, "admin")
    page = (await full.get(f"{BASE}/{row.id}", headers=token)).json()
    mine = [h for h in page["history"] if h["kind"] == "email_reply"]
    assert len(mine) == 1 and mine[0]["by"]["name"] == "Satish" and mine[0]["at"] and mine[0]["hint"] is None
    assert page["status"] == "waiting"


async def test_the_requester_and_a_copied_person_may_reply_too(db_session):
    row, satish, rakesh, raghav, asker = await setup(db_session)
    reader = FakeReader([mail(row, "mia@beacon.test", "Added the agreement.", id="a"), mail(row, "RAGHAV@beacon.test", "FYI", id="b")])
    result = await approval_reply.capture_replies(db_session, reader, NOW)
    assert result.captured == 2
    assert {line.by_id for line in await activity(db_session, row, "email_reply")} == {asker, raghav}


async def test_strangers_inactive_users_and_non_approvers_are_ignored_and_counted(db_session):
    row, satish, rakesh, raghav, asker = await setup(db_session)
    other = await make_user(db_session, role="ae", name="Alex AE", email="alex@beacon.test")  # active, but not on this request
    gone = await make_user(db_session, role="ceo", name="Gone", email="gone@beacon.test", is_active=False)
    from gtm.modules.events.models import EventApprovalRecord as R

    assert other and gone and R
    reader = FakeReader([mail(row, "stranger@outside.test", "Yes", id="1"), mail(row, "alex@beacon.test", "Yes", id="2"), mail(row, "gone@beacon.test", "Yes", id="3"), mail(row, "satish@beacon.test", "Fine", id="4")])
    result = await approval_reply.capture_replies(db_session, reader, NOW)
    assert result.captured == 1 and result.ignored["not_allowed"] == 3
    assert [line.ref["message_id"] for line in await activity(db_session, row, "email_reply")] == ["4"]


async def test_an_inactive_approver_is_not_matched_even_when_named_in_the_order(db_session):
    row, satish, *_ = await setup(db_session)
    from sqlalchemy import update

    from gtm.platform.identity import UserRecord

    await db_session.execute(update(UserRecord).where(UserRecord.id == satish).values(is_active=False))
    await db_session.commit()
    result = await approval_reply.capture_replies(db_session, FakeReader([mail(row, "satish@beacon.test", "Fine")]), NOW)
    assert result.captured == 0 and result.ignored["not_allowed"] == 1


async def test_matching_is_by_the_exact_token_never_a_similar_subject(db_session):
    row, *_ = await setup(db_session)
    similar = mail(row, "satish@beacon.test", "Fine", id="x", subject="Re: Approval needed: Example Summit, 33,500 USD", quoted=False)
    near = mail(row, "satish@beacon.test", "Fine", id="y", subject="Re: [Approval #00000000] Example Summit", quoted=False)
    result = await approval_reply.capture_replies(db_session, FakeReader([similar, near]), NOW)
    assert result.captured == 0 and result.ignored["no_token"] == 1 and result.ignored["no_request"] == 1
    # the token in the quoted footer alone (a reply whose subject was rewritten) still matches exactly
    rewritten = mail(row, "satish@beacon.test", "Fine", id="z", subject="Something else entirely")
    assert (await approval_reply.capture_replies(db_session, FakeReader([rewritten]), NOW)).captured == 1


async def test_sent_automatic_and_empty_mail_is_ignored(db_session):
    row, *_ = await setup(db_session)
    msgs = [mail(row, "satish@beacon.test", "Fine", id="s", labels=("SENT",)), mail(row, "satish@beacon.test", "Away", id="a", headers={"auto-submitted": "auto-replied"}), mail(row, "satish@beacon.test", "", id="e")]
    result = await approval_reply.capture_replies(db_session, FakeReader(msgs), NOW)
    assert result.captured == 0 and result.ignored["not_inbound"] == 1 and result.ignored["automatic"] == 1 and result.ignored["empty"] == 1


async def test_a_decision_looking_reply_never_changes_the_status_and_shows_the_hint(full, db_session):
    row, satish, rakesh, *_ = await setup(db_session)
    result = await approval_reply.capture_replies(db_session, FakeReader([mail(row, "rakesh@beacon.test", "Approved, go ahead")]), NOW)
    assert result.captured == 1
    await db_session.refresh(row)
    assert row.status == "waiting" and row.decided_at is None
    _, token = await person(db_session, "admin")
    page = (await full.get(f"{BASE}/{row.id}", headers=token)).json()
    line = next(h for h in page["history"] if h["kind"] == "email_reply")
    assert line["text"] == "Approved, go ahead" and line["hint"] == "This reply is not a decision. Approve or reject in the CRM."
    assert page["status"] == "waiting" and [h for h in page["history"] if h["kind"] == "decision"] == [] and page["can_decide"] is not None
    from gtm.modules.events.models import EventApprovalDecisionRecord

    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id == row.id))) == 0


async def test_a_long_reply_is_capped(db_session):
    row, *_ = await setup(db_session)
    await approval_reply.capture_replies(db_session, FakeReader([mail(row, "satish@beacon.test", "word " * 3000)]), NOW)
    (line,) = await activity(db_session, row, "email_reply")
    assert len(line.text) == 4000


# ---- the admin's test endpoint ----

async def test_the_test_endpoint_is_admin_only_reads_nothing_and_writes_nothing(full, db_session):
    row, *_ = await setup(db_session, email=False, capture=False)  # works with both switches off
    admin, token = await person(db_session, "admin")
    _, mia = await person(db_session, "marketing")
    _, fin = await person(db_session, "finance")
    sample = {"from_email": "satish@beacon.test", "text": "Yes, fine.\n\n" + QUOTED.format(ref=approval_email.reference(row.id))}
    assert (await full.post(f"{BASE}/email-reply-test", json=sample, headers=mia)).status_code == 403
    assert (await full.post(f"{BASE}/email-reply-test", json=sample, headers=fin)).status_code == 403
    before = (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord)), await db_session.scalar(select(func.count()).select_from(NotificationSendRecord)))
    done = await full.post(f"{BASE}/email-reply-test", json=sample, headers=token)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["outcome"] == "captured" and body["cleaned_text"] == "Yes, fine." and body["from_name"] == "Satish" and body["approval_id"] == str(row.id) and body["switch_on"] is False
    assert body["hint"] == "This reply is not a decision. Approve or reject in the CRM." and body["history_line"].startswith("Note by email from Satish: Yes, fine.")
    stranger = (await full.post(f"{BASE}/email-reply-test", json={**sample, "from_email": "who@outside.test"}, headers=token)).json()
    assert stranger["outcome"] == "not_allowed" and stranger["history_line"] is None
    none = (await full.post(f"{BASE}/email-reply-test", json={"from_email": "satish@beacon.test", "text": "Hello"}, headers=token)).json()
    assert none["outcome"] == "no_token"
    after = (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord)), await db_session.scalar(select(func.count()).select_from(NotificationSendRecord)))
    assert before == after and admin


# ---- the approval email carries the token, never a decision link ----

async def test_the_queued_approval_email_carries_the_reference_and_no_decision_link(db_session):
    row, satish, rakesh, raghav, asker = await setup(db_session, capture=False)
    from gtm.modules.events import foundation_api  # noqa: F401
    actor = await actor_of(db_session, asker, "marketing")
    queued = await approval_email.notify(db_session, row, "note", actor, "Quote attached", NOW)
    await db_session.commit()
    assert queued >= 1
    ref = approval_email.reference(row.id)
    assert ref.startswith("[Approval #") and len(ref) == len("[Approval #]") + 8
    rows = await sends(db_session)
    assert rows and all(ref in r.subject and ref in r.body for r in rows)
    assert all("/decide" not in r.body and "approve?" not in r.body.lower() for r in rows)
    assert approval_reply.switch_on(await config.get(db_session)) is False


# ---- the Gmail reader, against a fake Gmail ----

class FakeGmail:
    def __init__(self, messages):
        self.messages, self.sent = messages, 0

    async def recent_ids(self, token):
        assert token == "tkn"
        return list(self.messages)

    async def message(self, token, gmail_id):
        return self.messages.get(gmail_id)

    async def send(self, *a, **k):  # pragma: no cover - must never be called
        self.sent += 1


async def test_the_gmail_reader_keeps_only_mail_with_the_exact_token():
    keep = MailMessage(id="1", thread_id="t", labels=["INBOX"], headers={"subject": "Re: x [Approval #0a1b2c3d]"}, text="Fine")
    drop = MailMessage(id="2", thread_id="t", labels=["INBOX"], headers={"subject": "Newsletter"}, text="nothing")
    quoted = MailMessage(id="3", thread_id="t", labels=["INBOX"], headers={"subject": "Re: x"}, text="Fine\n> Reference: [Approval #0a1b2c3d]")
    gmail = FakeGmail({"1": keep, "2": drop, "3": quoted})

    async def token():
        return "tkn"

    found = await GmailReplyReader(gmail, token).recent()
    assert [m.id for m in found] == ["1", "3"] and gmail.sent == 0


async def test_the_reader_needs_read_access_or_nothing_is_read(db_session):
    from app.tasks.event_approval_replies import _token_for_sender
    from gtm.modules.events.approval_reply_reader import NeedsReadAccess

    with pytest.raises(NeedsReadAccess):  # no Report Sender connected with read access: no token, so no mailbox call
        await _token_for_sender(db_session)


async def test_activity_ref_unique_index_blocks_a_second_line_for_one_message(db_session):
    row, satish, *_ = await setup(db_session)
    from sqlalchemy.exc import IntegrityError

    from gtm.modules.events import approval_activity

    await approval_activity.record(db_session, row, "email_reply", "a", satish, NOW, {"message_id": "dup"})
    await db_session.commit()
    try:
        await approval_activity.record(db_session, row, "email_reply", "b", satish, NOW, {"message_id": "dup"})
        raise AssertionError("a second line for one message was written")
    except IntegrityError:
        await db_session.rollback()
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalRecord))) >= 1
