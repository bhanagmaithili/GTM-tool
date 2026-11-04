"""A deal's documents (spec 53.2): every file from the deal's email with no action, uploads, one row per file, archive and restore.

The sync runs against a real database; Gmail is a dict of attachment bytes, and nothing calls Claude or Google Docs.
"""
from __future__ import annotations

import uuid
import email.utils
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from app.clients.gmail_inbox import Attachment, EmailMessage, attachments_of
from app.services import personal_email_sync as pes
from gtm.modules.deals import documents, files
from tests.gtm.factories import bearer, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

DATE = "Mon, 26 Oct 2026 10:00:00 +0000"
PDF = b"%PDF-1.7 the proposal" + b"." * 40_000


@pytest.fixture(autouse=True)
def _nothing_paid_or_remote(monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    async def no_docs(body, **kwargs):
        return [], kwargs.get("token_data")

    monkeypatch.setattr(pes, "_generate_email_summary", nothing)
    monkeypatch.setattr(pes, "_ai_classify_email", nothing)
    monkeypatch.setattr(pes, "fetch_google_doc_context", no_docs)
    monkeypatch.setattr(pes, "refresh_system_tasks_for_entity", nothing)


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


async def _deal_with_buyer(db_session, domain="kyriba.example"):
    rep_email = f"rep-{uuid.uuid4().hex[:6]}@beacon.li"
    rep = await make_user(db_session, role="ae", email=rep_email)
    account = await make_account(db_session, name=f"Kyriba {uuid.uuid4().hex[:4]}", domain=domain)
    buyer = await make_prospect(db_session, account, email=f"pat@{domain}")
    deal = await make_deal(db_session, account, name="Kyriba - Beacon")
    await link_stakeholder(db_session, deal, buyer)
    return rep, rep_email, deal, f"pat@{domain}"


def _mail(mid, sender, to, *attachments, gmail_id=None):
    return EmailMessage(message_id=mid, gmail_id=gmail_id or uuid.uuid4().hex[:16], subject="Signed order form", from_addr=sender, from_name="Pat Lee",
                        to_addrs=[to], body_text="Attached, signed.", date=DATE, attachments=list(attachments))  # fmt: skip


async def _sync(db_session, rep, mailbox, gmail: dict[str, bytes], *messages):
    fetched: list[str] = []

    def fetch(gmail_id: str, attachment_id: str) -> bytes | None:
        fetched.append(attachment_id)
        return gmail.get(attachment_id)

    connection = SimpleNamespace(id="c1", email_address=mailbox, token_data={"token": "t"})
    stats = await pes.process_personal_emails(db_session, list(messages), connection, SimpleNamespace(id=rep), fetch_attachment=fetch)
    return stats, fetched


async def test_an_email_attachment_appears_in_documents_with_no_action(db_session):
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session)
    stats, _ = await _sync(db_session, rep, mailbox, {"a1": PDF}, _mail("<m1@kyriba.example>", pat, mailbox, Attachment("Order form.pdf", "application/pdf", len(PDF), "a1")))
    assert stats["documents_added"] == 1
    [doc] = await files.documents(db_session, deal)
    assert (doc.filename, doc.size_bytes, doc.from_email, doc.uploaded_by) == ("Order form.pdf", len(PDF), True, "Pat Lee")
    [source] = doc.sources
    assert source.kind == "email" and source.from_addr == pat and source.email_subject == "Signed order form" and source.email_id is not None


async def test_the_same_file_twice_is_one_row_with_both_sources(db_session, v1_api):
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "twice.example")
    await _sync(db_session, rep, mailbox, {"a1": PDF}, _mail("<m1@twice.example>", pat, mailbox, Attachment("Proposal.pdf", "application/pdf", len(PDF), "a1")))
    await _sync(db_session, rep, mailbox, {"a2": PDF}, _mail("<m2@twice.example>", mailbox, pat, Attachment("Proposal v2.pdf", "application/pdf", len(PDF), "a2")))
    answer = await v1_api.post(f"/api/v1/deals/{deal}/documents", files={"file": ("proposal.pdf", PDF, "application/pdf")}, headers=bearer(token_for(rep, "ae")))
    assert answer.status_code == 201, answer.text
    [doc] = await files.documents(db_session, deal)
    assert sorted(source.kind for source in doc.sources) == ["email", "email", "upload"]
    assert {source.filename for source in doc.sources} == {"Proposal.pdf", "Proposal v2.pdf", "proposal.pdf"}


async def test_logos_and_pasted_images_are_not_documents_and_bytes_are_fetched_once_per_message(db_session):
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "logo.example")
    logo = Attachment("logo.png", "image/png", 4_000, "logo")
    pasted = Attachment("image001.jpg", "image/jpeg", 90_000, "pasted", inline=True)
    chart = Attachment("chart.png", "image/png", 90_000, "chart")
    _, fetched = await _sync(db_session, rep, mailbox, {"logo": b"x" * 4_000, "pasted": b"y" * 90_000, "chart": b"z" * 90_000}, _mail("<m1@logo.example>", pat, mailbox, logo, pasted, chart))
    assert fetched == ["chart"]
    assert [doc.filename for doc in await files.documents(db_session, deal)] == ["chart.png"]


async def test_a_file_that_wont_fetch_still_files_the_email(db_session):
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "flaky.example")

    def broken(gmail_id, attachment_id):
        raise RuntimeError("Gmail said no")

    connection = SimpleNamespace(id="c1", email_address=mailbox, token_data={"token": "t"})
    msg = _mail("<m1@flaky.example>", pat, mailbox, Attachment("SOW.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 50_000, "a1"))
    stats = await pes.process_personal_emails(db_session, [msg], connection, SimpleNamespace(id=rep), fetch_attachment=broken)
    assert stats["activities_created"] == 1 and stats["emails_failed"] == 0 and stats["documents_added"] == 0


async def test_removing_archives_and_restore_brings_it_back(db_session, v1_api):
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "archive.example")
    await _sync(db_session, rep, mailbox, {"a1": PDF}, _mail("<m1@archive.example>", pat, mailbox, Attachment("MSA.pdf", "application/pdf", len(PDF), "a1")))
    [doc] = await files.documents(db_session, deal)
    headers = bearer(token_for(rep, "ae"))
    assert (await v1_api.delete(f"/api/v1/deals/{deal}/documents/{doc.id}", headers=headers)).status_code == 204
    assert await files.documents(db_session, deal) == []
    [gone] = await files.documents(db_session, deal, archived=True)
    assert gone.archived_at is not None and gone.archived_by
    assert (await db_session.execute(text("SELECT count(*) FROM deal_documents WHERE id = :id"), {"id": doc.id})).scalar() == 1  # Never deleted.
    # The same file arriving by email again doesn't undo a person's archive.
    await _sync(db_session, rep, mailbox, {"a2": PDF}, _mail("<m2@archive.example>", pat, mailbox, Attachment("MSA.pdf", "application/pdf", len(PDF), "a2")))
    assert await files.documents(db_session, deal) == []
    assert (await v1_api.post(f"/api/v1/deals/{deal}/documents/{doc.id}/restore", headers=headers)).status_code == 204
    assert [d.id for d in await files.documents(db_session, deal)] == [doc.id]


async def test_an_upload_appears_at_once_and_appears_for_everyone(db_session, v1_api, api):
    rep, _, deal, _ = await _deal_with_buyer(db_session, "upload.example")
    answer = await v1_api.post(f"/api/v1/deals/{deal}/documents", files={"file": ("Deck.pptx", b"deck", "application/vnd.ms-powerpoint")}, headers=bearer(token_for(rep, "ae")))
    assert answer.status_code == 201, answer.text
    other = await make_user(db_session, role="sdr")
    listed = await api.get(f"/api/v2/deals/{deal}/documents", headers=bearer(token_for(other, "sdr")))
    assert listed.status_code == 200 and [row["filename"] for row in listed.json()] == ["Deck.pptx"]
    assert listed.json()[0]["sources"][0]["kind"] == "upload"


async def test_the_same_file_is_one_row_per_deal_not_across_deals(db_session):
    rep, _, first, _ = await _deal_with_buyer(db_session, "one.example")
    _, _, second, _ = await _deal_with_buyer(db_session, "two.example")
    at = datetime(2026, 11, 4)
    for deal in (first, second):
        await documents.add_file(db_session, deal, PDF, filename="Same.pdf", content_type="application/pdf", kind="upload", at=at, user_id=rep, by_name="Ada")
    assert len(await files.documents(db_session, first)) == len(await files.documents(db_session, second)) == 1


def test_gmail_parts_say_which_files_are_attached_and_which_are_pasted_in():
    payload = {"mimeType": "multipart/mixed", "parts": [
        {"mimeType": "text/plain", "body": {"data": "aGk="}},
        {"mimeType": "image/png", "filename": "image001.png", "headers": [{"name": "Content-ID", "value": "<ii_1>"}], "body": {"attachmentId": "x1", "size": 30_000}},
        {"mimeType": "application/pdf", "filename": "Quote.pdf", "headers": [{"name": "Content-Disposition", "value": "attachment; filename=Quote.pdf"}], "body": {"attachmentId": "x2", "size": 120_000}},
        {"mimeType": "text/csv", "filename": "seats.csv", "body": {"data": "YSxi", "size": 3}},
    ]}  # fmt: skip
    found = attachments_of(payload)
    assert [(a.filename, a.inline, a.attachment_id, a.data) for a in found] == [("image001.png", True, "x1", None), ("Quote.pdf", False, "x2", None), ("seats.csv", False, "", b"a,b")]
    assert [documents.worth_keeping(a) for a in found] == [False, True, True]


class FakeGmail:
    """One mailbox: messages by Gmail id, found by Message-ID; attachment ids change on every fetch, as Gmail's do."""

    def __init__(self, messages: dict[str, tuple[EmailMessage, dict[str, bytes]]]):
        self.messages = messages
        self.fetches = 0

    def find_gmail_id(self, message_id):
        return next((gid for gid, (msg, _) in self.messages.items() if msg.message_id == message_id), None)

    def fetch_message(self, gmail_id):
        found = self.messages.get(gmail_id)
        if not found:
            return None
        self.fetches += 1
        msg, _ = found
        msg.attachments = [Attachment(a.filename, a.mime_type, a.size, f"{a.part_id}-{self.fetches}", a.data, a.inline, a.part_id) for a in msg.attachments]
        return msg

    def fetch_attachment(self, gmail_id, attachment_id):
        return self.messages[gmail_id][1][attachment_id.rsplit("-", 1)[0]]


async def _connect(db_session, user_id, mailbox):
    from app.models.user_email_connection import UserEmailConnection

    db_session.add(UserEmailConnection(user_id=user_id, email_address=mailbox, token_data={"token": "t"}))
    await db_session.flush()


async def test_after_180_days_an_email_file_opens_from_gmail_and_an_upload_is_kept(db_session, v1_api, monkeypatch):
    from app.services import deal_documents_gmail

    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "old.example")
    old_date = email.utils.format_datetime(datetime.now(timezone.utc) - timedelta(days=1))  # Synced while recent; aged below.
    attachment = Attachment("Old MSA.pdf", "application/pdf", len(PDF), "a1", part_id="2")
    msg = EmailMessage(message_id="<old@old.example>", gmail_id="g-old", subject="MSA", from_addr=pat, to_addrs=[mailbox], body_text="MSA", date=old_date, attachments=[attachment])
    await _sync(db_session, rep, mailbox, {"a1": PDF}, msg)
    upload = b"%PDF our own deck" + b"." * 30_000
    await v1_api.post(f"/api/v1/deals/{deal}/documents", files={"file": ("Deck.pdf", upload, "application/pdf")}, headers=bearer(token_for(rep, "ae")))
    now = datetime.utcnow()
    await db_session.execute(text("UPDATE deal_documents SET created_at = :old WHERE deal_id = :d"), {"d": deal, "old": now - timedelta(days=200)})  # Both old.

    assert (await documents.offload(db_session, now, apply=False)).files == 1  # Counting changes nothing.
    assert (await db_session.execute(text("SELECT count(*) FROM deal_documents WHERE deal_id = :d AND data IS NULL"), {"d": deal})).scalar() == 0
    count = await documents.offload(db_session, now, apply=True)
    assert (count.files, count.bytes) == (1, len(PDF))
    rows = {d.filename: d for d in await files.documents(db_session, deal)}
    assert rows["Old MSA.pdf"].opens_from_gmail and not rows["Deck.pdf"].opens_from_gmail  # A rep's upload is never taken out.

    await _connect(db_session, rep, mailbox)
    gmail = FakeGmail({"g-old": (msg, {"2": PDF})})
    monkeypatch.setattr(deal_documents_gmail, "_client", lambda connection: gmail)
    answer = await v1_api.get(f"/api/v1/deals/{deal}/documents/{rows['Old MSA.pdf'].id}/download", headers=bearer(token_for(rep, "ae")))
    assert answer.status_code == 200 and answer.content == PDF


async def test_the_backfill_counts_first_then_files_the_last_12_months(db_session):
    from app.services import deal_documents_gmail
    from tests.gtm.factories import add_activity

    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "back.example")
    await _connect(db_session, rep, mailbox)
    meta = {"synced_by_user_id": str(rep)}
    await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_message_id="<recent@back.example>", email_from=pat, created_by_id=rep, created_at=datetime(2026, 10, 1), metadata=meta)
    await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_message_id="<ancient@back.example>", email_from=pat, created_by_id=rep, created_at=datetime(2025, 6, 1), metadata=meta)
    recent = _mail("<recent@back.example>", pat, mailbox, Attachment("Pricing.pdf", "application/pdf", len(PDF), "", part_id="2"), Attachment("logo.png", "image/png", 3_000, "", part_id="3"), gmail_id="g1")
    ancient = _mail("<ancient@back.example>", pat, mailbox, Attachment("Old.pdf", "application/pdf", 10, "", part_id="2"), gmail_id="g2")
    gmail = FakeGmail({"g1": (recent, {"2": PDF, "3": b"l" * 3_000}), "g2": (ancient, {"2": b"x" * 10})})
    now = datetime(2026, 11, 4)

    dry = await deal_documents_gmail.backfill(db_session, now, apply=False, client=lambda connection: gmail)
    assert (dry["emails"], dry["files_seen"], dry["skipped_images"], dry["bytes_seen"]) == (1, 1, 1, len(PDF))
    assert await files.documents(db_session, deal) == []
    done = await deal_documents_gmail.backfill(db_session, now, apply=True, client=lambda connection: gmail)
    assert done["files_added"] == 1
    [doc] = await files.documents(db_session, deal)
    assert doc.filename == "Pricing.pdf" and doc.sources[0].email_id is not None
    again = await deal_documents_gmail.backfill(db_session, now, apply=True, client=lambda connection: gmail)
    assert again["files_added"] == 0 and len(await files.documents(db_session, deal)) == 1  # A rerun adds nothing twice.


async def test_the_backfill_files_on_generic_plans_as_in_production(db_session):
    """A long backfill runs each prepared insert many times on one connection, and Postgres then plans it without the values:
    ON CONFLICT must still find both partial unique indexes (prod, 4 Nov: "no unique or exclusion constraint matching")."""
    from app.services import deal_documents_gmail
    from tests.gtm.factories import add_activity

    await db_session.execute(text("SET plan_cache_mode = force_generic_plan"))
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "generic.example")
    await _connect(db_session, rep, mailbox)
    meta = {"synced_by_user_id": str(rep)}
    for n in (1, 2):
        await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_message_id=f"<m{n}@generic.example>", email_from=pat, created_by_id=rep, created_at=datetime(2026, 10, n), metadata=meta)
    mails = {f"g{n}": (_mail(f"<m{n}@generic.example>", pat, mailbox, Attachment("Pricing.pdf", "application/pdf", len(PDF), "", part_id="2"), gmail_id=f"g{n}"), {"2": PDF}) for n in (1, 2)}
    gmail = FakeGmail(mails)
    now = datetime(2026, 11, 4)

    done = await deal_documents_gmail.backfill(db_session, now, apply=True, client=lambda connection: gmail)
    again = await deal_documents_gmail.backfill(db_session, now, apply=True, client=lambda connection: gmail)
    assert (done["files_added"], again["files_added"]) == (1, 0)
    [doc] = await files.documents(db_session, deal)
    assert sorted(source.kind for source in doc.sources) == ["email", "email"]  # The same file on two emails, each once.


async def test_live_sync_files_on_generic_plans_as_in_production(db_session):
    """Live sync goes through the same insert: a second email bringing a file already on the deal, and the same email synced
    again, with Postgres planning without the values."""
    await db_session.execute(text("SET plan_cache_mode = force_generic_plan"))
    rep, mailbox, deal, pat = await _deal_with_buyer(db_session, "live.example")
    first = _mail("<m1@live.example>", pat, mailbox, Attachment("Proposal.pdf", "application/pdf", len(PDF), "a1"))
    second = _mail("<m2@live.example>", mailbox, pat, Attachment("Proposal v2.pdf", "application/pdf", len(PDF), "a2"))
    stats, _ = await _sync(db_session, rep, mailbox, {"a1": PDF, "a2": PDF}, first, second)
    assert stats["documents_added"] == 1
    await _sync(db_session, rep, mailbox, {"a1": PDF}, first)
    [doc] = await files.documents(db_session, deal)
    assert sorted(source.filename for source in doc.sources) == ["Proposal v2.pdf", "Proposal.pdf"]
