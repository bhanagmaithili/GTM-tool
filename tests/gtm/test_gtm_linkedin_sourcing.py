"""Posts at companies we don't know go to Sourcing 3 as signals, within Rakesh's caps (spec 47.4)."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.linkedin_watch import engage, posts, signals_run
from gtm.modules.linkedin_watch.models import PostRecord, SourcingSendRecord
from gtm.modules.linkedin_watch.vocabulary import SIGNALS_DAILY, SIGNALS_SLOT
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.queue_fields import latest_signals
from gtm.platform.secrets import seal
from tests.gtm.factories import make_account, make_user
from tests.gtm.sourcing_helpers import FakeStudio, account, output
from tests.gtm.test_gtm_linkedin_watch import NOW as _NOW

NOW = _NOW.replace(hour=20, minute=0)
WEBHOOK = f"https://external.beacon.li/api/v1/webhook/{'a' * 24}/runWorkflow?apiKey=test"
_n = iter(range(1, 10_000))


async def _post(session, domain: str | None, name: str = "Company", *, test: bool = False, route_to: str = "sourcing") -> PostRecord:
    n = next(_n)
    post, _ = await posts.store_post(
        session, post_url=f"https://www.linkedin.com/feed/update/urn:li:activity:{7390000000000000000 + n}/", post_id=None, author_name=f"Hiring Lead {n}", author_url=f"https://www.linkedin.com/in/lead-{n}/",
        author_headline="VP Professional Services", author_company=name, text=f"We're hiring implementation consultants ({n})", post_age="1d", now=NOW - timedelta(minutes=n), is_test=test,
    )  # fmt: skip
    await posts.add_engagement(session, post, who_name="Srikrishnan Ganesan", who_url="https://www.linkedin.com/in/srikrishnang/", who_company="Rocketlane", kind="competitor_comment", comment="Great role", source="competitor_watch", now=NOW)
    post.category, post.route, post.priority, post.why, post.classified_at = "high_intent", route_to, 2, "Hiring for implementation.", NOW
    post.company_guess = {"name": name, "domain_guess": domain} if domain else None
    return post


async def _slot(session, *, webhook: bool = True) -> StudioJobSlotRecord:
    slot = await session.get(StudioJobSlotRecord, SIGNALS_SLOT)
    slot.enabled, slot.webhook_sealed = True, seal(WEBHOOK) if webhook else None
    return slot


async def test_the_slot_has_no_webhook_until_rakesh_pastes_it_and_nothing_is_sent_before(db_session):
    studio = FakeStudio()
    slot = await _slot(db_session, webhook=False)  # The test fixtures give every workflow a webhook. Migration 241 gives this one none.
    assert (slot.kind, slot.studio_id, slot.ready) == ("workflow", "6ae977133b3f545cf6896ff5", False)
    await _post(db_session, "wellsky.com", "WellSky")
    assert await signals_run.send_due(db_session, NOW, studio) == 0 and not studio.started
    await _slot(db_session)
    assert await signals_run.send_due(db_session, NOW, studio) == 1


async def test_unknown_companies_go_as_signals_and_known_recent_and_domainless_ones_stay_home(db_session):
    studio = FakeStudio()
    await _slot(db_session)
    await make_account(db_session, name="Known Co", domain="known.com")
    wellsky, neogov, known, recent, nameless = [await _post(db_session, domain, name) for domain, name in (("wellsky.com", "WellSky"), ("neogov.com", "NEOGOV"), ("known.com", "Known Co"), ("seen.com", "Seen"), (None, "Mystery"))]
    wellsky_two = await _post(db_session, "https://www.wellsky.com/careers", "WellSky")
    db_session.add(SourcingSendRecord(domain="seen.com", post_ref=recent.id, sent_at=NOW - timedelta(days=89), is_test=False))
    assert await signals_run.send_due(db_session, NOW, studio) == 2
    sent = studio.started[0][1]
    assert sent["run_type"] == "signals" and {item["domain"] for item in sent["accounts"]} == {"wellsky.com", "neogov.com"}
    well = next(item for item in sent["accounts"] if item["domain"] == "wellsky.com")
    assert well["company_name"] == "WellSky" and len(well["signals"]) == 2
    assert well["signals"][0] | {"id": ""} == {"id": "", "person": well["signals"][0]["person"], "title": "VP Professional Services", "action": "engaged_competitor_post", "post_text": well["signals"][0]["post_text"],
                                                "post_url": well["signals"][0]["post_url"], "source": "competitor_watch", "signado_score": None, "signado_reason": None, "at": well["signals"][0]["at"]}
    assert {post.id: post.sourcing_note for post in (wellsky, wellsky_two, neogov, known, recent, nameless)} == {wellsky.id: "sent", wellsky_two.id: "sent", neogov.id: "sent", known.id: "known", recent.id: "recent", nameless.id: "no_domain"}
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SIGNALS_SLOT))
    assert (run.status, run.motion, run.is_test, run.workflow_id, run.section) == ("running", None, False, "6ae977133b3f545cf6896ff5", "sales") and sent["crm_run_id"] == str(run.id)
    await _post(db_session, "later.com", "Later")
    assert await signals_run.send_due(db_session, NOW + timedelta(minutes=1), studio) == 0  # One run at a time.


async def test_twenty_accounts_a_day_and_a_domain_again_only_after_90_days(db_session):
    studio = FakeStudio()
    await _slot(db_session)
    waiting = [await _post(db_session, f"company{index}.com", f"Company {index}") for index in range(SIGNALS_DAILY + 5)]
    assert await signals_run.send_due(db_session, NOW, studio) == SIGNALS_DAILY
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SIGNALS_SLOT))
    run.status = "succeeded"
    assert await signals_run.send_due(db_session, NOW + timedelta(hours=1), studio) == 0  # Today's 20 are used.
    assert sum(1 for post in waiting if post.sourcing_at is None) == 5  # The rest wait for tomorrow, unmarked.
    assert await signals_run.send_due(db_session, NOW + timedelta(days=1), studio) == 5
    again = await _post(db_session, "company0.com", "Company 0")
    (await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.status == "running"))).status = "succeeded"
    assert await signals_run.send_due(db_session, NOW + timedelta(days=2), studio) == 0 and again.sourcing_note == "recent"
    later = await _post(db_session, "company0.com", "Company 0")
    assert await signals_run.send_due(db_session, NOW + timedelta(days=91), studio) == 1 and later.sourcing_note == "sent"


async def test_a_test_run_is_made_only_of_test_posts_and_a_failed_start_loses_nothing(db_session):
    studio = FakeStudio()
    await _slot(db_session)
    real, fake = await _post(db_session, "real.com", "Real"), await _post(db_session, "fake.com", "Fake", test=True)
    from gtm.integrations.studio import StudioError

    studio.fail_start = StudioError("Studio answered 500")
    assert await signals_run.send_due(db_session, NOW, studio) == 0 and real.sourcing_at is None and not (await db_session.scalars(select(StudioRunRecord))).all()
    studio.fail_start = None
    assert await signals_run.send_due(db_session, NOW, studio) == 1 and real.sourcing_note == "sent" and fake.sourcing_at is None
    (await db_session.scalar(select(StudioRunRecord))).status = "succeeded"
    assert await signals_run.send_due(db_session, NOW + timedelta(minutes=1), studio) == 1
    runs = (await db_session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at))).all()
    assert sorted(run.is_test for run in runs) == [False, True] and fake.sourcing_note == "sent"


async def test_what_the_workflow_finds_lands_in_each_motions_queue_and_the_approved_account_gets_its_first_item(db_session):
    studio = FakeStudio()
    await _slot(db_session)
    ae = await make_user(db_session, role="ae", name="Bhavya")
    wellsky, neogov, partner = await _post(db_session, "wellsky.com", "WellSky"), await _post(db_session, "neogov.com", "NEOGOV"), await _post(db_session, "sihelp.com", "SI Help")
    assert await signals_run.send_due(db_session, NOW, studio) == 3
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SIGNALS_SLOT))
    why = "Hiring Lead 1 posted that WellSky is hiring implementation consultants."
    found = output(
        [account("wellsky.com", "WellSky", motion="M2", why_now=why, signal_ids=[str(wellsky.id)]), account("neogov.com", "NEOGOV", motion="M1", why_now="NEOGOV is hiring.", signal_ids=[str(neogov.id)])],
        motion="SIGNALS", cross_routed=[account("sihelp.com", "SI Help", motion="M3", signal_ids=[str(partner.id)])],
    )  # fmt: skip
    body = {"workflow": "sourcing.signals", "crm_run_id": str(run.id), "status": "succeeded", "output": json.dumps(json.dumps(found))}
    assert (await results.receive(db_session, body, NOW + timedelta(minutes=30))) == {"ok": True}
    rows = {row.domain: row for row in (await db_session.scalars(select(SourcingAccountRecord))).all()}
    assert {domain: (row.motion, row.section, row.status) for domain, row in rows.items()} == {
        "wellsky.com": ("M2", "sales", "pending_review"), "neogov.com": ("M1", "sales", "pending_review"), "sihelp.com": ("M3", "partner", "pending_review"),
    }
    assert latest_signals(rows["wellsky.com"].research)[0] == f"Why now: {why}"
    # Approved and given to an AE: the post that found it is that AE's first thing to engage on.
    company = await make_account(db_session, name="WellSky", domain="wellsky.com", assigned_to_id=ae)
    rows["wellsky.com"].company_id = company
    assert await signals_run.first_items(db_session, rows["wellsky.com"], NOW) == 1 and await signals_run.first_items(db_session, rows["wellsky.com"], NOW) == 0
    mine = (await engage.mine(db_session, ae, NOW)).engage
    assert [(row.account.name, row.high_intent, row.deal_risk, row.post_url) for row in mine] == [("WellSky", True, False, wellsky.post_url)]
