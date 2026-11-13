"""Send test email from the sequence preview (Rakesh, 13 Nov): the email as written for a prospect goes to the logged-in rep's own address
and never to the prospect. It isn't logged, counted or part of any campaign."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select, text

from gtm.modules.outreach import draft_preview, drafter, preview_test
from gtm.modules.outreach.models import DraftPreviewRecord, OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import preview as sequence_preview
from gtm.modules.sequences.schemas import PreviewIn, PreviewTestIn, PreviewWriteIn, StepIn, Variant
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from tests.gtm.test_gtm_outreach import company_for, email_step, make_inbox, person, rep_actor, sequence_with, set_slot, soon
from tests.gtm.test_gtm_outreach_aliases import AliasGmail, connect_main

_i = OutreachInboxRecord
OWN_WORDS = StepIn(kind="email", wait_amount=3, ai_draft=False, thread_reply=False, subject="A question for {{company}}", body="Hi {{first_name}}, worth a call?")
A_AND_B = StepIn(kind="email", wait_amount=5, ai_draft=False, thread_reply=False, subject="Idea for {{company}}", body="Hi {{first_name}}, version A.", variant_b=Variant(subject="Thought for {{company}}", body="Hi {{first_name}}, version B."))


@pytest.fixture
def gmail() -> AliasGmail:
    return AliasGmail()


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    """Outside production only listed addresses can be emailed: the team's own, here."""
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@beacon.li")
    monkeypatch.setattr(get_settings(), "gmail_client_id", "client")


async def scene(session, *, own: bool = True):
    rep = await rep_actor(session, inboxes=0)
    if own:
        await connect_main(session, rep)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana")
    sequence = await sequence_with(session, rep, [email_step(), OWN_WORDS, A_AND_B, StepIn(kind="call", wait_amount=1, title="Call them")])
    await set_slot(session)
    me = (await session.get(UserRecord, rep.user_id)).email
    return rep, contact, sequence, me


async def have_it_written(session, rep, contact, sequence, body="Hi Dana,\n\nSaw the news about Acme."):
    await sequence_preview.write(session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1]))
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview"))
    row = await session.scalar(select(DraftPreviewRecord).where(DraftPreviewRecord.run_id == run.id))
    await drafter.finish(session, run, status="succeeded", output={"drafts": [{"draft_id": str(row.id), "subject": "Quick question, Dana", "body": body}]}, error=None, now=soon())
    await session.commit()


async def test_what_the_writer_wrote_goes_to_the_reps_own_address_and_nowhere_else(db_session, gmail):
    rep, contact, sequence, me = await scene(db_session)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert [(one.kind, one.email) for one in seen.test_from] == [("own", "ada@beacon.li")]
    with pytest.raises(Unprocessable, match="Have it written for them first"):
        await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=1))
    await have_it_written(db_session, rep, contact, sequence)

    sent = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=1))
    assert (sent.to, sent.sent_from, sent.sent) == (me, "ada@beacon.li", 1)
    (went,) = gmail.sent
    theirs = (await db_session.get(ProspectRecord, contact)).email
    assert went["message"]["To"] == me and theirs not in str(went["message"]) and went["message"]["From"] == "Ada Rep <ada@beacon.li>"
    assert went["message"]["Subject"] == "[Test] Quick question, Dana" and gmail.tokens == ["main-access"]
    assert went["text"].startswith("This is a test of step 1 of Campaign, as it reads for Dana Lee. Only you got it: nothing went to them.") and "Saw the news about Acme." in went["text"]

    # Not a draft, not in a campaign, not on their timeline.
    assert await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact)) == 0
    assert (await db_session.execute(text("select count(*) from activities where contact_id = :c"), {"c": contact})).scalar_one() == 0
    assert (await db_session.execute(text("select count(*) from enrollments where contact_id = :c"), {"c": contact})).scalar_one() == 0


async def test_a_step_with_its_own_words_sends_them_filled_in_and_an_a_and_b_step_sends_both(db_session, gmail):
    rep, contact, sequence, me = await scene(db_session)
    sent = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2))
    assert sent.sent == 1 and gmail.sent[0]["message"]["Subject"].startswith("[Test] A question for Acme") and "Hi Dana, worth a call?" in gmail.sent[0]["text"]
    both = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=3))
    a, b = gmail.sent[1], gmail.sent[2]
    assert both.sent == 2 and a["message"]["Subject"].startswith("[Test A] Idea for Acme") and "version A." in a["text"]
    assert b["message"]["Subject"].startswith("[Test B] Thought for Acme") and "Hi Dana, version B." in b["text"] and {one["message"]["To"] for one in gmail.sent} == {me}
    with pytest.raises(Unprocessable, match="for an email step"):
        await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=4))


async def test_from_an_outreach_inbox_of_theirs_it_counts_nothing(db_session, gmail):
    rep, contact, sequence, me = await scene(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    inbox.signature = "Ada Rep\nBeacon"
    warming = await make_inbox(db_session, rep, "ada.new@trybeacon.co", status="warming", started=soon())
    paused = await make_inbox(db_session, rep, "ada.paused@trybeacon.co", status="paused")
    other = await rep_actor(db_session, inboxes=1)
    theirs = await db_session.scalar(select(_i).where(_i.user_id == other.user_id))
    await db_session.flush()
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert [(one.kind, one.email) for one in seen.test_from] == [("own", "ada@beacon.li"), ("mailbox", "ada@trybeacon.co")]  # not the warming or paused one, never another rep's

    sent = await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2, from_inbox_id=inbox.id))
    went = gmail.sent[0]
    assert (sent.to, sent.sent_from) == (me, "ada@trybeacon.co") and went["message"]["From"] == "Ada Rep <ada@trybeacon.co>" and went["text"].rstrip().endswith("Ada Rep\nBeacon")
    await db_session.refresh(inbox)
    assert (inbox.sent_today, inbox.sent_today_manual, inbox.next_send_at) == (0, 0, None)
    for bad, why in ((warming.id, "warming up"), (paused.id, "can't send right now"), (theirs.id, "one of your own inboxes"), (uuid.uuid4(), "one of your own inboxes")):
        with pytest.raises(Unprocessable, match=why):
            await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2, from_inbox_id=bad))
    assert len(gmail.sent) == 1


async def test_what_stops_a_test(db_session, gmail, monkeypatch):
    rep, contact, sequence, _ = await scene(db_session, own=False)
    assert (await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))).test_from == []
    with pytest.raises(Unprocessable, match="own mailbox isn't connected"):
        await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2))
    await connect_main(db_session, rep)
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=uuid.uuid4())
    with pytest.raises(Conflict, match="viewing as someone else"):
        await sequence_preview.test_email(db_session, viewing, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2))
    # Outside production, a rep whose own address isn't listed gets nothing.
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example")
    with pytest.raises(Unprocessable):
        await sequence_preview.test_email(db_session, rep, gmail, sequence, PreviewTestIn(prospect_id=contact, number=2))
    assert gmail.sent == [] and draft_preview.WRITES_PER_HOUR == 30 and preview_test.NO_OWN
