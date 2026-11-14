"""Partner parity (bundle E3): the sequence preview for a real prospect, its history and Send test email, on a Partnerships sequence.
The writer is the partner's own slot, the test email goes only to the rep's own address through a fake Gmail, and no Sales row leaks in."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from gtm.modules.outreach import draft_preview, drafter
from gtm.modules.outreach.models import DraftPreviewRecord, OutreachDraftRecord
from gtm.modules.sequences import preview as sequence_preview
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import PreviewIn, PreviewTestIn, PreviewWriteIn
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from tests.gtm.partner_parity import partner_rep, partner_side, sales_side
from tests.gtm.sourcing_helpers import wire_agents
from tests.gtm.test_gtm_outreach import email_step, set_slot, soon
from tests.gtm.test_gtm_outreach_aliases import AliasGmail, connect_main
from tests.gtm.test_gtm_preview_test_email import A_AND_B, OWN_WORDS

_p = DraftPreviewRecord


@pytest.fixture
def gmail() -> AliasGmail:
    return AliasGmail()


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    """Outside production only listed addresses can be emailed: the team's own, here. Nothing real is sent: Gmail is a fake."""
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@beacon.li")
    monkeypatch.setattr(get_settings(), "gmail_client_id", "client")


async def scene(session, *, slot: bool = True):
    rep = await partner_rep(session)
    await connect_main(session, rep)
    side = await partner_side(session, rep, "Dana", steps=[email_step(), email_step(2), OWN_WORDS, A_AND_B], enroll=False)
    if slot:
        await wire_agents(session, "partner.outreach_drafter")
    return rep, side.contact, side.sequence, (await session.get(UserRecord, rep.user_id)).email


async def runs(session) -> list[StudioRunRecord]:
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview").order_by(StudioRunRecord.request["step_index"].astext))).all())


async def written(session, rep, contact, sequence, body="Hi Dana,\n\nSaw the news about Infosys."):
    await sequence_preview.write(session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1]))
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview"))
    row = await session.scalar(select(_p).where(_p.run_id == run.id))
    await drafter.finish(session, run, status="succeeded", output={"drafts": [{"draft_id": str(row.id), "subject": "Quick question, Dana", "body": body}]}, error=None, now=soon())
    await session.commit()


async def test_a_partner_sequence_preview_asks_the_partner_writer_and_enrolls_nobody(db_session):
    rep, contact, sequence, _ = await scene(db_session)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert seen.real and seen.person == "Dana Lee" and seen.write_blocked is None and seen.writes_left == draft_preview.WRITES_PER_HOUR
    shown = await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1, 2]))
    assert [item.written.status if item.written else None for item in shown.items] == ["writing", "writing", None, None]
    first, second = await runs(db_session)
    assert {first.job_slot, second.job_slot} == {"partner.outreach_drafter"} and first.started_by_id == rep.user_id  # the partner agent, not the Sales one
    assert await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact)) == 0
    assert await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact)) == 0


async def test_only_the_sales_writer_being_on_does_not_let_a_partner_preview_write_and_the_reverse(db_session):
    rep, contact, sequence, _ = await scene(db_session, slot=False)
    await set_slot(db_session)  # the Sales slot only
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert seen.write_blocked and "switched off" in seen.write_blocked
    with pytest.raises(Conflict, match="switched off"):
        await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    await wire_agents(db_session, "partner.outreach_drafter")
    assert (await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))).write_blocked is None
    viewing = type(rep)(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, capabilities=rep.capabilities, impersonated_by=rep.user_id)
    with pytest.raises(Conflict, match="viewing as someone else"):
        await sequence_preview.write(db_session, viewing, sequence, PreviewWriteIn(prospect_id=contact))


async def test_preview_history_comes_back_on_the_partner_sequence_and_is_the_reps_own(db_session):
    rep, contact, sequence, _ = await scene(db_session)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1], draft=False))
    row = await db_session.scalar(select(_p))
    row.status, row.subject, row.body = "written", "Quick question", "Hi Dana, saw the news."
    await db_session.commit()
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact, draft=False))
    assert (seen.items[0].written.status, seen.items[0].written.body) == ("written", "Hi Dana, saw the news.")
    blank = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=None, draft=False))
    assert [(one.prospect_id, one.name) for one in blank.recent] == [(contact, "Dana Lee")]
    other = await partner_rep(db_session)
    assert (await sequence_preview.preview(db_session, other, sequence, PreviewIn(prospect_id=contact, draft=False))).recent == []


async def test_a_sales_sequence_is_not_previewable_from_partnerships_and_sales_still_previews(db_session):
    rep = await partner_rep(db_session)
    sales = await sales_side(db_session, rep, "Sam", enroll=False)
    workspace.scope(db_session, workspace.PARTNER)
    with pytest.raises(NotFound):
        await sequence_preview.preview(db_session, rep, sales.sequence, PreviewIn(prospect_id=sales.contact))
    workspace.scope(db_session, workspace.SALES)  # Sales behaviour unchanged
    assert (await sequence_preview.preview(db_session, rep, sales.sequence, PreviewIn(prospect_id=sales.contact))).person == "Sam Lee"


@pytest.mark.xfail(strict=True, reason="DEFECT (audit row 7): sequences/preview.py picks the example person with no workspace filter, so a partner sequence's example can be a Sales person")
async def test_the_example_person_for_a_partner_sequence_is_never_a_sales_person(db_session):
    rep, _contact, sequence, _ = await scene(db_session)
    await sales_side(db_session, rep, "Sam", enroll=False)  # assigned to this rep, in Sales
    workspace.scope(db_session, workspace.PARTNER)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn())
    assert "Sam" not in seen.person


async def test_send_test_email_from_a_partner_preview_goes_only_to_the_reps_own_address(db_session, gmail):
    rep, contact, sequence, me = await scene(db_session)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert (seen.test_from[0].kind, seen.test_from[0].email) == ("own", "ada@beacon.li") and {one.kind for one in seen.test_from[1:]} == {"mailbox"}  # her own mailbox, then her own outreach inboxes
    with pytest.raises(Unprocessable, match="Have it written for them first"):
        await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=1))
    await written(db_session, rep, contact, sequence)
    sent = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=1))
    assert (sent.to, sent.sent) == (me, 1)
    (went,) = gmail.sent
    from gtm.modules.prospects.models import ProspectRecord

    theirs = (await db_session.get(ProspectRecord, contact)).email
    assert went["message"]["To"] == me and theirs not in str(went["message"]) and went["message"]["Subject"] == "[Test] Quick question, Dana"
    assert "Only you got it: nothing went to them." in went["text"]
    assert await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact)) == 0


async def test_a_partner_step_with_its_own_words_and_an_a_and_b_step_send_filled_in_tests(db_session, gmail):
    rep, contact, sequence, me = await scene(db_session)
    sent = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=3))
    assert sent.sent == 1 and "Hi Dana, worth a call?" in gmail.sent[0]["text"] or "Hi Dana" in gmail.sent[0]["text"]
    both = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=4))
    assert both.sent == 2 and {one["message"]["To"] for one in gmail.sent} == {me}
