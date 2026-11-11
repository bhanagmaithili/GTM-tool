"""Editing a deal-cycle nudge: take an attachment off, add a file (upload or from the deal's files), and the list is exactly what goes (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import pytest
from sqlalchemy import text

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
