"""An email on a deal clears the deal-cycle item it completes, with the email as proof (P0, 4 Nov: the Anaqua case)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select

from gtm.modules.dealcycle import emails, views
from gtm.modules.dealcycle.models import CommitmentRecord, DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import BEACON, DRAFT, ITEM_COMMITMENT, ITEM_DRAFT, ITEM_TAG, LADDER_TAGS, OPEN, PROSPECT, SENT_GMAIL
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from gtm.tools import clear_done_by_email
from tests.gtm.factories import add_activity, make_account, make_deal, make_user

NOW = utc_now_naive()


async def _deal(session, domain="anaqua.example"):
    ae = await make_user(session, role="ae", name="Ada", email=f"ada-{uuid.uuid4().hex[:6]}@beacon.li")
    account = await make_account(session, name="Anaqua", domain=domain, assigned_to_id=ae)
    return ae, await make_deal(session, account, name="Anaqua - Beacon", stage="demo_done", assigned_to_id=ae)


async def _email(session, deal, sender, to, *, hours_ago=1, subject="Following up", content="", thread=None):
    return await add_activity(session, type="email", source="personal_email_sync", deal_id=deal, email_from=sender, email_to=to, email_subject=subject, content=content,
                              created_at=NOW - timedelta(hours=hours_ago), metadata={"gmail_thread_id": thread} if thread else {})  # fmt: skip


def _reminder(deal, item_type, item_id, label):
    return ReminderRecord(deal_id=deal, item_type=item_type, item_id=item_id, label=label, clock_from=NOW - timedelta(days=3), steps_sent=[], created_at=NOW - timedelta(days=3))


async def _draft(session, deal, to, **values):
    draft = DealDraftRecord(deal_id=deal, prompt_key="deal.followup_accepted", channel="email", to_emails=to, cc_emails=[], subject="Next steps", status=DRAFT, created_at=NOW - timedelta(days=2), updated_at=NOW - timedelta(days=2), **values)
    session.add(draft)
    await session.flush()
    session.add(_reminder(deal, ITEM_DRAFT, str(draft.id), "Draft waiting: Next steps"))
    return draft


async def _open(session, item_type, item_id):
    return await session.scalar(select(ReminderRecord).where(ReminderRecord.item_type == item_type, ReminderRecord.item_id == item_id))


async def never(*args, **kwargs):
    raise AssertionError("no commitment, so no AI read")


async def test_the_reps_own_follow_up_from_gmail_clears_the_waiting_draft_with_the_email_and_it_can_be_reopened(db_session):
    ae, deal = await _deal(db_session)
    draft = await _draft(db_session, deal, ["Dana@anaqua.example"])
    other = await _draft(db_session, deal, ["legal@anaqua.example"])  # someone else: stays
    sent = await _email(db_session, deal, "ada@beacon.li", "dana@anaqua.example")
    cleared = await emails.on_email(db_session, sent, NOW, check=never)
    assert [item.kind for item in cleared] == ["draft"]
    await db_session.commit()
    await db_session.refresh(draft)
    await db_session.refresh(other)
    assert (draft.status, draft.cleared_by_activity_id, other.status) == (SENT_GMAIL, sent, DRAFT)
    reminder = await _open(db_session, ITEM_DRAFT, str(draft.id))
    assert reminder.resolved_at is not None and (reminder.resolved_by_activity_id, reminder.resolved_reason) == (sent, "draft")
    # The Deal cycle tab shows it among what went, with the email, and Reopen puts it back.
    page = await views.page(db_session, Actor(user_id=ae, email="ada@beacon.li", name="Ada", role="ae"), rep_id=None, now=NOW)
    [card] = [card for card in page.sent if card.id == draft.id]
    assert card.status == SENT_GMAIL and card.cleared_by.activity_id == sent and card.cleared_by.subject == "Following up"


async def test_a_reply_on_the_same_thread_clears_its_draft_and_answers_waiting_on_us_unless_they_wrote_again(db_session):
    _, deal = await _deal(db_session, "thread.example")
    draft = await _draft(db_session, deal, ["dana@thread.example"], thread_id="t-1")
    db_session.add(_reminder(deal, ITEM_TAG, str(deal), LADDER_TAGS["waiting_on_us"]))
    await _email(db_session, deal, "dana@thread.example", "ada@beacon.li", hours_ago=30)
    ours = await _email(db_session, deal, "ada@beacon.li", "cfo@thread.example", hours_ago=2, thread="t-1")
    assert {item.kind for item in await emails.on_email(db_session, ours, NOW, check=never)} == {"draft", "answered"}
    tag = await _open(db_session, ITEM_TAG, str(deal))
    assert tag.resolved_at is not None and tag.resolved_by_activity_id == ours

    # Elsewhere they wrote again after our email: still waiting on us.
    _, deal2 = await _deal(db_session, "again.example")
    db_session.add(_reminder(deal2, ITEM_TAG, str(deal2), LADDER_TAGS["waiting_on_us"]))
    older = await _email(db_session, deal2, "ada@beacon.li", "dana@again.example", hours_ago=10)
    await _email(db_session, deal2, "dana@again.example", "ada@beacon.li", hours_ago=5)
    assert await emails.on_email(db_session, older, NOW, check=never) == []
    # Their email answers "gone quiet", but never "waiting on us".
    _, deal3 = await _deal(db_session, "quiet.example")
    db_session.add(_reminder(deal3, ITEM_TAG, str(deal3), LADDER_TAGS["gone_quiet"]))
    theirs = await _email(db_session, deal3, "dana@quiet.example", "ada@beacon.li")
    assert [item.kind for item in await emails.on_email(db_session, theirs, NOW, check=never)] == ["answered"]


async def test_a_commitment_is_done_only_when_the_read_says_the_email_keeps_it_and_stays_open_when_it_cant_read(db_session):
    _, deal = await _deal(db_session, "promise.example")
    ours = CommitmentRecord(deal_id=deal, owner_side=BEACON, text="Send the security pack", status=OPEN, due_at=NOW - timedelta(days=1), created_at=NOW - timedelta(days=4), updated_at=NOW - timedelta(days=4))
    theirs = CommitmentRecord(deal_id=deal, owner_side=PROSPECT, text="Send the user count", status=OPEN, created_at=NOW - timedelta(days=4), updated_at=NOW - timedelta(days=4))
    db_session.add_all([ours, theirs])
    await db_session.flush()
    db_session.add(_reminder(deal, ITEM_COMMITMENT, str(ours.id), "We said: Send the security pack"))
    asked: list[str] = []

    async def unreadable(session, promise, email, **_):
        asked.append(promise)
        return None  # no AI, the budget or the cap: leave it open

    sent = await _email(db_session, deal, "ada@beacon.li", "dana@promise.example", content="Attached: our security pack.")
    assert await emails.on_email(db_session, sent, NOW, check=unreadable) == [] and asked == ["Send the security pack"]  # only our side's
    assert ours.status == OPEN

    async def yes(session, promise, email, **_):
        return "security pack" in email

    assert [item.kind for item in await emails.on_email(db_session, sent, NOW, check=yes)] == ["commitment"]
    assert (ours.status, ours.done_activity_id, theirs.status) == ("done", sent, OPEN)
    assert (await _open(db_session, ITEM_COMMITMENT, str(ours.id))).resolved_by_activity_id == sent
    view = await views.deal_view(db_session, Actor(user_id=uuid.uuid4(), email="x@beacon.li", name="Admin", role="admin"), deal, NOW)
    [done] = [item for item in view.commitments if item.id == ours.id]
    assert done.done_by is not None and done.done_by.activity_id == sent


async def test_the_tool_lists_what_was_already_open_without_changing_anything_then_clears_it(db_session):
    _, deal = await _deal(db_session, "backlog.example")
    draft = await _draft(db_session, deal, ["dana@backlog.example"])
    await _email(db_session, deal, "ada@beacon.li", "dana@backlog.example")
    await db_session.commit()
    found, counts = await clear_done_by_email.sweep(db_session, NOW, apply=False)
    assert [(item.kind, item.item_id) for item, _ in found] == [("draft", str(draft.id))] and counts["draft"] == 1
    await db_session.rollback()
    await db_session.refresh(draft)
    assert draft.status == DRAFT  # the dry run changed nothing
    found, _ = await clear_done_by_email.sweep(db_session, NOW, apply=True, check=never)
    await db_session.commit()
    await db_session.refresh(draft)
    assert draft.status == SENT_GMAIL and len(found) == 1



async def test_live_sync_clears_the_draft_an_email_from_gmail_did(db_session, monkeypatch):
    """The live path: Gmail sync files the rep's own email on the deal, and the waiting draft to the same buyer is done."""
    from app.services import personal_email_sync as pes
    from tests.gtm import test_gtm_deal_documents as docs

    async def nothing(*args, **kwargs):
        return None

    async def no_docs(body, **kwargs):
        return [], kwargs.get("token_data")

    for name in ("_generate_email_summary", "_ai_classify_email", "refresh_system_tasks_for_entity"):
        monkeypatch.setattr(pes, name, nothing)  # nothing paid for or remote
    monkeypatch.setattr(pes, "fetch_google_doc_context", no_docs)
    rep, mailbox, deal, buyer = await docs._deal_with_buyer(db_session, "live-cycle.example")
    draft = await _draft(db_session, deal, [buyer])
    draft.created_at = datetime(2026, 10, 1)
    await db_session.commit()
    stats, _ = await docs._sync(db_session, rep, mailbox, {}, docs._mail("<ours@beacon.li>", mailbox, buyer))
    assert stats["deal_cycle_cleared"] == 1
    await db_session.refresh(draft)
    assert draft.status == SENT_GMAIL and draft.cleared_by_activity_id is not None



async def test_an_email_not_clearly_the_accounts_clears_a_draft_but_no_ai_reads_it_and_only_people_on_it_see_its_subject(db_session):
    """Privacy (train 19): mail not clearly mapped to the account still clears what it did (that's mapping); no AI reads it for
    a commitment, and its subject is shown only to the people on it."""
    owner, deal = await _deal(db_session, "unmapped.example")
    other = await make_user(db_session, role="ae", name="Bea", email=f"bea-{uuid.uuid4().hex[:6]}@beacon.li")
    draft = await _draft(db_session, deal, ["pat@investor.example"])
    db_session.add(CommitmentRecord(deal_id=deal, owner_side=BEACON, text="Send the numbers", status=OPEN, created_at=NOW - timedelta(days=4), updated_at=NOW - timedelta(days=4)))
    sent = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="ada@beacon.li", email_to="pat@investor.example",
                              email_subject="Board numbers", content="Numbers attached.", created_by_id=owner, created_at=NOW - timedelta(hours=1),
                              metadata={"synced_by_user_id": str(owner)})  # fmt: skip
    assert [item.kind for item in await emails.on_email(db_session, sent, NOW, check=never)] == ["draft"]  # `never` raises if asked
    await db_session.commit()
    await db_session.refresh(draft)
    assert draft.status == SENT_GMAIL
    assert (await emails.proofs(db_session, {sent}, owner))[sent].subject == "Board numbers"  # theirs: on it
    assert (await emails.proofs(db_session, {sent}, other))[sent].subject is None  # not on it: no subject
    assert (await emails.proofs(db_session, {sent}, None))[sent].subject is None
    found, _ = await clear_done_by_email.sweep(db_session, NOW, apply=False)
    assert all(proof.subject is None for _, proof in found if proof.activity_id == sent)


async def test_a_clearly_mapped_email_from_johns_mailbox_is_shared_and_read_for_the_commitment(db_session):
    _, deal = await _deal(db_session, "mapped.example")
    john = await make_user(db_session, role="admin", name="John", email=f"john-{uuid.uuid4().hex[:6]}@beacon.li")
    other = await make_user(db_session, role="ae", name="Bea", email=f"bea-{uuid.uuid4().hex[:6]}@beacon.li")
    promise = CommitmentRecord(deal_id=deal, owner_side=BEACON, text="Send the security pack", status=OPEN, created_at=NOW - timedelta(days=4), updated_at=NOW - timedelta(days=4))
    db_session.add(promise)
    sent = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal, email_from="john@beacon.li", email_to="dana@mapped.example",
                              email_subject="Security pack", content="Attached: the security pack.", created_by_id=john, created_at=NOW - timedelta(hours=1),
                              metadata={"synced_by_user_id": str(john)})  # fmt: skip
    asked: list[str] = []

    async def yes(session, promise, email, **_):
        asked.append(email)
        return True

    assert [item.kind for item in await emails.on_email(db_session, sent, NOW, check=yes)] == ["commitment"]
    assert "security pack" in asked[0] and promise.status == "done"
    assert (await emails.proofs(db_session, {sent}, other))[sent].subject == "Security pack"  # the account's own domain: shared
