"""Editing a deal-cycle nudge: take an attachment off, add a file (upload or from the deal's files), and the list is exactly what goes (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.dealcycle import drafts, files, intake
from gtm.modules.dealcycle.drafts import CycleDraftEdit
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import insert_row
from tests.gtm.test_gtm_deal_cycle import NOW, FakeTokens, FakeWorkspace, allow, connected, scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail

pytestmark = pytest.mark.asyncio
MB = 1024 * 1024


async def _file(session, deal, name="Pilot.pdf", data=b"%PDF-1 small", source="upload", **more):
    return await insert_row(session, "deal_documents", deal_id=deal.id, filename=name, content_type="application/pdf", size_bytes=len(data), data=data if source != "drive" else None, source=source, created_at=NOW, **more)


async def _draft(session, deal, **item):
    return await intake.save_draft(session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Hi Dana", "attachments": [], **item}, NOW)


def _one(document_id, name="x"):
    return {"name": name, "url": "", "reason": "", "document_id": str(document_id)}


async def test_a_rep_adds_deal_files_and_takes_one_off_and_what_is_listed_is_what_is_kept(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    first, second = await _file(db_session, deal, "A.pdf"), await _file(db_session, deal, "B.pdf")
    draft = await _draft(db_session, deal)
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(first), _one(second)]), NOW)
    assert [item["name"] for item in draft.attachments] == ["A.pdf", "B.pdf"] and all(item["reason"] == files.USER_REASON for item in draft.attachments)
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(second)]), NOW)
    assert [item["name"] for item in draft.attachments] == ["B.pdf"] and str(first) in draft.removed_attachments
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(first), _one(second)]), NOW)  # added again: no longer "taken off"
    assert str(first) not in draft.removed_attachments


async def test_a_removed_attachment_stays_removed_when_the_agent_rewrites_it_and_a_added_file_stays(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    drive = await _file(db_session, deal, "Plan", source="drive", drive_web_view_link="https://drive.google.com/file/d/abc/view")
    mine = await _file(db_session, deal, "Mine.pdf")
    draft = await _draft(db_session, deal)
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(drive), _one(mine)]), NOW)
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(mine)]), NOW)  # the Drive one comes off
    assert str(drive) in draft.removed_attachments and "https://drive.google.com/file/d/abc/view" in draft.removed_attachments
    again = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Hi again", "attachments": [{"name": "Plan", "url": "https://drive.google.com/file/d/abc/view"}]}, NOW, into=draft)
    assert [item["name"] for item in again.attachments] == ["Mine.pdf"]  # the agent's proposal didn't bring it back; the rep's file stayed


async def test_a_file_from_another_deal_or_an_archived_one_is_taken_off_with_a_reason(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    _, _, _, other = await scene(db_session, with_sdr=False)
    elsewhere = await _file(db_session, other, "Theirs.pdf")
    gone = await _file(db_session, deal, "Gone.pdf", archived_at=NOW)
    draft = await _draft(db_session, deal)
    await drafts.edit(db_session, ae, draft.id, CycleDraftEdit(attachments=[_one(elsewhere), _one(gone)]), NOW)
    assert draft.attachments == [] and any("isn't on this deal" in flag for flag in draft.flags) and any("taken off the deal's files" in flag for flag in draft.flags)


async def test_the_send_attaches_the_listed_files_once_and_a_file_taken_off_the_deal_since_blocks_it_before_anything_goes(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    keep, drop = await _file(db_session, deal, "Keep.pdf", b"keep-bytes"), await _file(db_session, deal, "Drop.pdf", b"drop-bytes")
    gmail = FakeGmail()
    draft = await _draft(db_session, deal, prompt_key="deal.intro_email")
    await drafts.edit(db_session, sdr, draft.id, CycleDraftEdit(attachments=[_one(keep), _one(drop)]), NOW)
    await drafts.edit(db_session, sdr, draft.id, CycleDraftEdit(attachments=[_one(keep)]), NOW)
    await drafts.approve(db_session, sdr, draft.id, NOW)
    # The file is archived between approval and the send: nothing goes, in plain words.
    await db_session.execute(text("UPDATE deal_documents SET archived_at = :at WHERE id = :id"), {"at": NOW, "id": keep})
    await db_session.commit()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["failed"] == 1 and gmail.sent == []
    assert "taken off the deal's files" in (draft.error or "")


async def test_the_send_carries_exactly_the_edited_files_and_a_second_run_sends_nothing_more(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    keep, drop = await _file(db_session, deal, "Keep.pdf", b"keep-bytes"), await _file(db_session, deal, "Drop.pdf", b"drop-bytes")
    gmail = FakeGmail()
    draft = await _draft(db_session, deal, prompt_key="deal.intro_email")
    await drafts.edit(db_session, sdr, draft.id, CycleDraftEdit(attachments=[_one(keep), _one(drop)]), NOW)
    await drafts.edit(db_session, sdr, draft.id, CycleDraftEdit(attachments=[_one(keep)]), NOW)
    await drafts.approve(db_session, sdr, draft.id, NOW)
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["sent"] == 1
    message = gmail.sent[0]["message"]
    assert [(part.get_filename(), part.get_content()) for part in message.iter_attachments()] == [("Keep.pdf", b"keep-bytes")]
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW)) == {"sent": 0, "failed": 0} and len(gmail.sent) == 1


async def test_files_over_25_mb_together_are_refused_in_plain_words_before_anything_is_sent(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    big = [await _file(db_session, deal, f"Big{n}.pdf", b"x" * (14 * MB)) for n in range(2)]
    gmail = FakeGmail()
    draft = await _draft(db_session, deal, prompt_key="deal.intro_email")
    await drafts.edit(db_session, sdr, draft.id, CycleDraftEdit(attachments=[_one(one) for one in big]), NOW)
    with pytest.raises(Unprocessable, match="25 MB"):
        await drafts.approve(db_session, sdr, draft.id, NOW)
    assert gmail.sent == [] and draft.status == "draft"
    # Even if one got past approval (a file replaced since), the send refuses before Gmail is asked.
    draft.status = "approved"
    await db_session.commit()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["failed"] == 1 and gmail.sent == [] and "25 MB" in (draft.error or "")


async def _send_with(session, monkeypatch, sdr, ae, deal, drive_rows, workspace):
    await connected(session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    gmail = FakeGmail()
    draft = await _draft(session, deal, prompt_key="deal.intro_email")
    await drafts.edit(session, sdr, draft.id, CycleDraftEdit(attachments=[_one(one) for one in drive_rows]), NOW)
    await drafts.approve(session, sdr, draft.id, NOW)
    assert (await drafts.run_sends(session, gmail, workspace, FakeTokens(), NOW))["sent"] == 1
    return gmail.sent[0]["message"]


async def test_a_drive_file_the_rep_can_read_goes_as_the_file_and_a_google_doc_as_a_pdf_with_no_link_left_in_the_words(db_session, monkeypatch):
    from gtm.integrations.google_workspace import DriveBlob

    ae, sdr, _, deal = await scene(db_session)
    sheet = await _file(db_session, deal, "Plan.xlsx", source="drive", drive_file_id="f1", drive_web_view_link="https://drive.google.com/file/d/f1/view")
    doc = await _file(db_session, deal, "Notes", source="drive", drive_file_id="f2", drive_web_view_link="https://docs.google.com/document/d/f2/edit")
    google = FakeWorkspace()
    google.blobs = {"f1": DriveBlob("Plan.xlsx", "application/vnd.ms-excel", b"xlsx-bytes"), "f2": DriveBlob("Notes.pdf", "application/pdf", b"%PDF-notes")}
    message = await _send_with(db_session, monkeypatch, sdr, ae, deal, [sheet, doc], google)
    assert sorted((part.get_filename(), part.get_content()) for part in message.iter_attachments()) == [("Notes.pdf", b"%PDF-notes"), ("Plan.xlsx", b"xlsx-bytes")]
    assert "drive.google.com" not in message.get_body().get_content() and "docs.google.com" not in message.get_body().get_content()


async def test_a_drive_file_that_cannot_be_fetched_stays_a_link_and_one_over_what_is_left_of_25_mb_does_too(db_session, monkeypatch):
    from gtm.integrations.google_workspace import DriveBlob

    ae, sdr, _, deal = await scene(db_session)
    hidden = await _file(db_session, deal, "Hidden", source="drive", drive_file_id="h1", drive_web_view_link="https://drive.google.com/file/d/h1/view")
    big = await _file(db_session, deal, "Big", source="drive", drive_file_id="b1", drive_web_view_link="https://drive.google.com/file/d/b1/view")
    google = FakeWorkspace()
    google.blobs = {"b1": DriveBlob("Big.pdf", "application/pdf", b"x" * (25 * MB + 1))}  # h1 isn't readable by the rep
    message = await _send_with(db_session, monkeypatch, sdr, ae, deal, [hidden, big], google)
    body = message.get_body().get_content()
    assert list(message.iter_attachments()) == [] and "https://drive.google.com/file/d/h1/view" in body and "/d/b1/" not in body and "/d/up-0/" in body  # the big one goes as a shared copy


async def test_a_google_link_on_a_draft_that_is_not_a_deal_file_is_attached_at_the_send_too_and_a_folder_or_video_never_is(db_session):
    from gtm.integrations.google_workspace import DriveBlob

    ae, _, _, deal = await scene(db_session, with_sdr=False)
    google = FakeWorkspace()
    google.blobs = {"d1": DriveBlob("Deck.pdf", "application/pdf", b"deck")}
    items = [{"name": "Deck", "url": "https://docs.google.com/presentation/d/d1/edit"}, {"name": "Folder", "url": "https://drive.google.com/drive/folders/fo1"}, {"name": "Video", "url": "https://youtu.be/abc"}]
    attach, covered = await files.to_attach(db_session, deal.id, items, google, ae.user_id)
    assert [name for name, _, _ in attach] == ["Deck.pdf"] and covered == {items[0]["url"]} and google.fetched == ["d1"]
    attach, covered = await files.to_attach(db_session, deal.id, items)  # at Approve nothing is fetched
    assert attach == [] and covered == set()


async def test_a_drive_file_too_big_to_attach_goes_as_a_copy_shared_view_only_with_exactly_the_people_on_the_email(db_session, monkeypatch):
    from gtm.integrations.google_workspace import DriveBlob

    ae, sdr, _, deal = await scene(db_session)
    huge = await _file(db_session, deal, "Huge", source="drive", drive_file_id="g1", drive_web_view_link="https://drive.google.com/file/d/g1/view")
    google = FakeWorkspace()
    google.blobs = {"g1": DriveBlob("Huge.mp4", "video/mp4", b"x" * (26 * MB))}
    message = await _send_with(db_session, monkeypatch, sdr, ae, deal, [huge], google)
    body = message.get_body().get_content()
    assert list(message.iter_attachments()) == [] and "https://drive.google.com/file/d/up-0/view" in body and "/d/g1/" not in body
    assert google.uploaded[0]["parent"] == "copies-folder" and list(google.shares) == ["up-0"] and google.shares["up-0"][0] == "dana@acme.example" and all(email.endswith(("@acme.example", "@beacon.li")) for email in google.shares["up-0"])  # the To and Cc of that email, nobody else


async def test_when_google_will_not_share_the_copy_with_someone_the_original_link_stays_and_the_draft_says_so(db_session, monkeypatch):
    from gtm.integrations.google_workspace import DriveBlob

    ae, sdr, _, deal = await scene(db_session)
    huge = await _file(db_session, deal, "Huge", source="drive", drive_file_id="g1", drive_web_view_link="https://drive.google.com/file/d/g1/view")
    google = FakeWorkspace()
    google.no_google = {"dana@acme.example"}
    google.blobs = {"g1": DriveBlob("Huge.mp4", "video/mp4", b"x" * (26 * MB))}
    message = await _send_with(db_session, monkeypatch, sdr, ae, deal, [huge], google)
    assert "https://drive.google.com/file/d/g1/view" in message.get_body().get_content()
    from gtm.modules.dealcycle.models import DealDraftRecord

    draft = (await db_session.scalars(select(DealDraftRecord.flags).order_by(DealDraftRecord.created_at.desc()).limit(1))).first()
    assert any("would not share a copy with dana@acme.example" in flag for flag in draft)
    assert google.trashed == ["up-0"]  # no copy left behind, shared with whoever Google did accept


async def test_google_refusing_to_share_with_an_address_is_reported_per_address_and_other_failures_are_not_swallowed():
    import httpx
    import pytest as _pytest

    from gtm.integrations.google_workspace import GoogleError, GoogleWorkspace

    class Tokens:
        async def access_token(self, user_id):
            return "t"

    calls = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request.url.params.get("sendNotificationEmail"), request.content))
        if request.method == "PATCH":
            return httpx.Response(200, json={})
        if b"outlook.example" in request.content:
            return httpx.Response(400, json={"error": {"message": "invalidSharingRequest"}})
        if b"boom.example" in request.content:
            return httpx.Response(500, json={})
        return httpx.Response(200, json={"id": "perm"})

    google = GoogleWorkspace(Tokens(), transport=httpx.MockTransport(answer))
    import uuid

    refused = await google.share_view_only(uuid.uuid4(), "f1", ["dana@acme.example", "bob@outlook.example"])
    assert refused == ["bob@outlook.example"]
    shares = [call for call in calls if call[0] == "POST"]
    assert all(call[2] == "false" and b'"role": "reader"' in call[3] and b'"type": "user"' in call[3] for call in shares)  # view only, by address, no notice
    with _pytest.raises(GoogleError):
        await google.share_view_only(uuid.uuid4(), "f1", ["x@boom.example"])


async def test_the_copy_is_shared_with_the_to_and_cc_once_in_lower_case_and_never_the_sender():
    from gtm.modules.dealcycle import shared_copies

    assert shared_copies.people(["Dana@Acme.example", "dana@acme.example ", "Sam@beacon.li", "", "bob@acme.example"], "sam@Beacon.li") == ["dana@acme.example", "bob@acme.example"]
