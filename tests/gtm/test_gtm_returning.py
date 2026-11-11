"""Accounts that come back are re-qualified on today's criteria before anything is spent on them (Rakesh, 5 Nov)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select

from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent import watchlist
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.sourcing import backlog, ignored, qualify, returning
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account, make_user

NOW = datetime(2026, 11, 6, 4, 0)


async def slot_on(session, on: bool = True) -> None:
    slot = await session.get(StudioJobSlotRecord, returning.SLOT) or StudioJobSlotRecord(key=returning.SLOT, kind="workflow", schedule="")
    slot.enabled, slot.webhook_sealed = on, "sealed" if on else None
    session.add(slot)
    await session.flush()


def sourcing(name: str, company, status: str = "ignored", reason: str | None = "review_later", back: date | None = None, **extra) -> SourcingAccountRecord:
    return SourcingAccountRecord(
        section="sales", motion="M1", domain=f"{name.lower()}.com", company_name=name, company_id=company, status=status, ignore_reason=reason if status == "ignored" else None, review_after=back,
        research={}, research_history=[], routing_notes=[], **extra,
    )  # fmt: skip


async def verdict_run(session, accounts, answers: dict[str, dict]) -> None:
    """The qualifier's reply for what it was sent."""
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == returning.SLOT).order_by(StudioRunRecord.queued_at.desc()).limit(1))
    assert run is not None, "nothing was sent to the qualifier"
    await qualify.finish(session, run, status="succeeded", output={"accounts": [{"domain": a.domain, **answers[a.name]} for a in accounts]}, error=None, now=NOW)
    await session.commit()


async def test_nothing_happens_without_a_qualifier_slot(db_session):
    company = await make_account(db_session, name="Quiet", domain="quiet.com")
    snoozed = sourcing("Quiet", company, status="snoozed", reason=None)
    snoozed.snoozed_until = NOW.date() - timedelta(days=1)
    db_session.add(snoozed)
    await db_session.commit()

    assert await backlog.wake_snoozed(db_session, NOW.date()) == 1
    assert await returning.scan(db_session, NOW) == 0 and await returning.send_due(db_session, NOW) == 0
    assert (await db_session.scalars(select(returning.AccountReturnRecord))).all() == []
    await db_session.refresh(snoozed)
    assert snoozed.status == "backlog"


async def test_a_passed_review_date_is_qualified_and_only_a_target_goes_back_and_gets_an_intent_watch(db_session):
    await slot_on(db_session)
    target = await make_account(db_session, name="Hot", domain="hot.com", account_status="dnd")
    needs = await make_account(db_session, name="Maybe", domain="maybe.com", account_status="dnd")
    non = await make_account(db_session, name="Never", domain="never.com", account_status="dnd")
    rows = [sourcing("Hot", target, back=NOW.date()), sourcing("Maybe", needs, back=NOW.date()), sourcing("Never", non, reason="not_a_fit", back=NOW.date() - timedelta(days=2))]
    db_session.add_all(rows)
    await db_session.commit()

    assert await returning.scan(db_session, NOW) == 3
    assert await returning.scan(db_session, NOW) == 0  # the same return isn't made twice
    assert await returning.send_due(db_session, NOW) == 3
    assert (await db_session.get(AccountRecord, target)).icp_check == icp_verdict.NEEDED
    await watchlist.reconcile(db_session, NOW)
    assert (await db_session.scalars(select(IntentWatchRecord))).all() == []  # being re-qualified: not watched

    await qualify.plan(db_session, NOW, allowed=True)
    accounts = [await db_session.get(AccountRecord, company) for company in (target, needs, non)]
    await verdict_run(db_session, accounts, {"Hot": {"verdict": "Target", "tier": "A", "reason": "Fits today"}, "Maybe": {"verdict": "Needs review", "reason": "Unclear"}, "Never": {"verdict": "Non-target", "reason": "Too small"}})
    for row in rows:
        await db_session.refresh(row)
    hot, maybe, never = rows
    # Only a qualified account goes back to Account Research; one that needs review does too, to be verified; Non-target stays ignored.
    assert (hot.status, maybe.status, never.status) == ("pending_review", "pending_review", "ignored")
    assert (await db_session.get(AccountRecord, non)).account_status != "not_a_fit"  # recorded only: no Not a fit, no rejected prospects

    await watchlist.reconcile(db_session, NOW)
    watched = {row.domain: row for row in (await db_session.scalars(select(IntentWatchRecord))).all()}
    assert set(watched) == {"hot.com"} and watched["hot.com"].trigger_reason == watchlist.RETURNED  # cold and DND included

    # Annie approving the one that needed review qualifies it.
    await returning.annie_approved(db_session, [needs], None, NOW)
    await watchlist.reconcile(db_session, NOW)
    assert {row.domain for row in (await db_session.scalars(select(IntentWatchRecord))).all()} == {"hot.com", "maybe.com"}


async def test_a_day_sends_at_most_the_cap(db_session):
    await slot_on(db_session)
    for number in range(5):
        company = await make_account(db_session, name=f"Back {number}", domain=f"back{number}.com")
        await returning.came_back(db_session, company, returning.SNOOZE, NOW + timedelta(minutes=number))
    await db_session.commit()
    assert await returning.send_due(db_session, NOW, cap=3) == 3
    assert await returning.send_due(db_session, NOW + timedelta(hours=1), cap=3) == 0  # the day's room is used
    assert await returning.send_due(db_session, NOW + timedelta(days=1), cap=3) == 2


async def test_unignore_waits_for_the_verdict_and_falls_back_to_review_if_none_comes(db_session):
    await slot_on(db_session)
    annie = await make_user(db_session, role="sdr", name="Annie")
    company = await make_account(db_session, name="Again", domain="again.com")
    again = sourcing("Again", company, reason="not_a_fit", back=NOW.date() + timedelta(days=90))
    db_session.add(again)
    await db_session.commit()

    outcome = await ignored.unignore(db_session, annie, {"sales"}, [again.id], None, NOW)
    assert outcome.changed == 1
    await db_session.refresh(again)
    assert again.status == "ignored" and again.review_after is None  # held until its verdict
    await returning.send_due(db_session, NOW)
    await qualify.plan(db_session, NOW, allowed=True)
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == returning.SLOT))
    await qualify.note_failure(db_session, run)
    await db_session.commit()
    await db_session.refresh(again)
    assert again.status == "pending_review"


async def test_the_gated_upload_accounts_arent_swept_in(db_session):
    await slot_on(db_session)
    waiting = await make_account(db_session, name="Uploaded", domain="uploaded.com", icp_check=icp_verdict.NEEDED)
    await db_session.commit()
    assert await qualify.plan(db_session, NOW, allowed=True) == 0
    assert (await db_session.get(AccountRecord, waiting)).icp_check == icp_verdict.NEEDED


async def test_by_default_only_returning_accounts_are_qualified_not_the_gated_uploads(db_session):
    await slot_on(db_session)
    uploaded = await make_account(db_session, name="Gated", domain="gated.com", icp_check=icp_verdict.NEEDED)
    back = await make_account(db_session, name="Back", domain="back.com")
    await returning.came_back(db_session, back, returning.SNOOZE, NOW)
    await db_session.commit()
    await returning.send_due(db_session, NOW)

    assert await qualify.plan(db_session, NOW, allowed=True) == 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == returning.SLOT))
    assert {item["domain"] for item in (await qualify.build(db_session, run))["accounts"]} == {"back.com"}
    assert (await db_session.get(AccountRecord, uploaded)).icp_check == icp_verdict.NEEDED


async def test_the_qualifier_sends_the_real_payload_and_reads_both_the_accounts_and_the_others_lists(db_session):
    """Claude, 5 Nov: the workflow reads company_name, drops past 20, and answers {accounts: qualified with a tier, others: the rest}."""
    await slot_on(db_session)
    hot = await make_account(db_session, name="Hot Co", domain="hot.com", icp_verdict="Needs review", icp_reason="Last year: unclear", created_at=NOW - timedelta(days=3))
    maybe = await make_account(db_session, name="Maybe Co", domain="maybe.com", created_at=NOW - timedelta(days=3))
    never = await make_account(db_session, name="Never Co", domain="never.com", created_at=NOW - timedelta(days=3))
    rows = [sourcing("Hot Co", hot, back=NOW.date()), sourcing("Maybe Co", maybe, back=NOW.date()), sourcing("Never Co", never, reason="not_a_fit", back=NOW.date())]
    db_session.add_all(rows)
    # The three are the oldest: accounts made in one transaction all carry the same now(), and the batch is the 20 oldest.
    for number in range(22):  # past the batch of 20: the rest wait for the next run
        company = await make_account(db_session, name=f"Extra {number}", domain=f"extra{number}.com")
        await returning.came_back(db_session, company, returning.SNOOZE, NOW + timedelta(minutes=number + 1))
    await db_session.commit()
    await returning.scan(db_session, NOW)
    assert await returning.send_due(db_session, NOW, cap=50) == 25
    assert await qualify.plan(db_session, NOW, allowed=True) == 20
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == returning.SLOT))
    payload = await qualify.build(db_session, run)
    assert payload["run_type"] == qualify.RUN_TYPE and "mode" not in payload and len(payload["accounts"]) == 20
    first = next(item for item in payload["accounts"] if item["domain"] == "hot.com")
    assert set(first) == {"domain", "company_name", "signals", "past_context"} and first["company_name"] == "Hot Co" and first["signals"] == []
    assert first["past_context"]["returning"]["why"] == returning.REVIEW_DATE
    assert first["past_context"]["last_verdict"]["reason"] == "Last year: unclear"

    # The real answer shape: the qualified in "accounts" (a tier, evidence), the rest in "others" (a verdict, no tier).
    await qualify.finish(
        db_session, run, status="succeeded", error=None, now=NOW,
        output={
            "accounts": [{"domain": "hot.com", "company": "Hot Co", "verdict": "Target", "motion": "M1", "tier": "A", "reason": "Fits today", "evidence": {"funding": "Series C"}}],
            "others": [{"domain": "maybe.com", "company": "Maybe Co", "verdict": "Needs review", "motion": "M2", "reason": "Unclear services team"}, {"domain": "never.com", "company": "Never Co", "verdict": "Non-target", "reason": "Too small"}],
        },
    )  # fmt: skip
    await db_session.commit()
    for row in rows:
        await db_session.refresh(row)
    assert [row.status for row in rows] == ["pending_review", "pending_review", "ignored"]
    verdicts = {row.company_id: (row.verdict, row.reason) for row in (await db_session.scalars(select(returning.AccountReturnRecord).where(returning.AccountReturnRecord.company_id.in_([hot, maybe, never])))).all()}
    assert verdicts == {hot: ("Target", "Fits today"), maybe: ("Needs review", "Unclear services team"), never: ("Non-target", "Too small")}
    assert (await db_session.get(AccountRecord, maybe)).icp_verdict == "Needs review" and (await db_session.get(AccountRecord, maybe)).icp_check == icp_verdict.DONE
    assert (await db_session.get(AccountRecord, never)).account_status != "not_a_fit"
    await watchlist.reconcile(db_session, NOW)
    watched = {row.domain for row in (await db_session.scalars(select(IntentWatchRecord))).all()}
    assert "hot.com" in watched and not {"maybe.com", "never.com"} & watched  # Needs review waits for Annie; Non-target is only recorded
