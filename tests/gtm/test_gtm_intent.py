"""Intent tracking: who's on the watchlist, who gets checked when, what's sent to Studio and what comes back."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select, text, update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import board
from gtm.modules.deals.filters import DealFilters
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent import alerts, schedule, sweep, watchlist
from gtm.modules.intent.models import IntentAlertRecord, IntentScoreRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.vocabulary import segment_of_deal
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import backlog, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform.identity import UserPermissionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio


@pytest.fixture(autouse=True)
def _meddpicc_asks_nothing(monkeypatch):
    """What a stage asks of MEDDPICC before a move has its own tests (test_gtm_meddpicc_moves.py)."""
    from unittest.mock import AsyncMock

    from app.api.v1.endpoints import deals as classic_deals

    monkeypatch.setattr(classic_deals, "_check_meddpicc", AsyncMock())

NOW = datetime(2026, 10, 29, 12, 0)  # A Thursday.
TODAY = NOW.date()
INTENT_WORKFLOW = "6ae4e694ad6068e510e41545"


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def deal_on(session, domain: str, stage: str, *, entered: datetime | None = None, **columns: Any):
    company = await make_account(session, name=domain.split(".")[0].title(), domain=domain)
    deal = await make_deal(session, company, name=f"{domain.split('.')[0].title()} - Beacon", stage=stage, stage_entered_at=entered or NOW - timedelta(days=30), **columns)
    return company, deal


async def watched(session) -> dict[str, IntentWatchRecord]:
    return {row.domain: row for row in (await session.scalars(select(IntentWatchRecord))).all()}


async def set_intent(session, **changes: Any) -> None:
    row = await sourcing_settings.load(session)
    row.intent = {**schedule.settings_of(row), **changes}
    await session.flush()


def output(*events: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {"event": "run.completed", "run_id": "x", "mode": "event", "counts": {"items": 1, "checked": 1, "high_intent": 0, "errors": 0}, "events": list(events), "results": [{"domain": "acme.com", "status": "ok"}], "health": {"ok": True, "issues": []}, **fields}


def updated(domain: str = "acme.com", **fields: Any) -> dict[str, Any]:
    return {
        "event": "intent.updated", "idempotency_key": f"{domain}:2026-10-29", "domain": domain, "deal_id": None, "intent_score": 7, "previous_intent_score": 4, "trend": "rising",
        "new_signals": [{"type": "hiring", "detail": "6 implementation roles", "date": "2026-10-20", "source_url": "https://example.org/jobs", "strength": "strong", "is_trigger": True}],
        "negative_signals": [{"type": "layoffs", "detail": "CS cuts"}], "careers": {}, "checked_at": "2026-10-29T04:00:00", "note": "", **fields,
    }  # fmt: skip


def trigger(domain: str = "acme.com", **fields: Any) -> dict[str, Any]:
    return {
        "event": "intent.high_trigger", "idempotency_key": f"high:{domain}", "domain": domain, "deal_id": None, "intent_score": 9, "trend": "rising", "triggers": [{"title": "New VP"}], "notify": "ae",
        "alert": {
            "title": "New VP of Implementation", "kind": "buying_signal", "deal_status": "Cold for 3 months", "why_now": "Started this week", "past_context": "Went cold on timing", "suggested_next_step": "Email the new VP",
            "evidence": [{"title": "Post", "url": "https://example.org/post"}, "not a link"], "contacts": [{"name": "Dana Lee", "title": "VP", "email": "dana@acme.com"}],
        }, **fields,
    }  # fmt: skip


async def run_with(session, studio: FakeStudio, *events: dict[str, Any], **fields: Any) -> StudioRunRecord:
    run = await schedule.check_now(session, await make_user(session, role="ae"), domain_value="acme.com", company_id=None, company_name="Acme", deal_id=None, sourcing_account_id=None, now=NOW)
    await runs.tick(session, studio, NOW)
    await session.refresh(run)
    assert run.status == "running", run.error
    studio.finish(run.execution_id, output(*events, **fields))
    await runs.tick(session, studio, NOW + timedelta(minutes=5))
    await session.refresh(run)
    return run


@pytest.mark.parametrize(
    ("stage", "age", "revisit", "segment"),
    [
        ("new_stage_18", 1, None, "active"), ("demo_done", 1, None, "active"), ("msa_review", 1, None, "active"),
        ("reprospect", 1, None, "hot"), ("nurture", 1, None, "hot"), ("backlog", 1, None, "hot"),
        ("on_hold", 1, date(2026, 11, 15), "hot"), ("on_hold", 1, date(2027, 6, 1), "warm"), ("on_hold", 1, None, "warm"),
        ("cold", 1, None, "warm"), ("closed_lost", 100, None, "warm"), ("closed_lost", 400, None, "longtail"),
        ("not_a_fit", 1, None, "longtail"), ("churned", 1, None, "longtail"), ("closed_won", 1, None, "client"), ("closed", 1, None, None),
    ],
)
def test_each_stage_has_its_segment(stage, age, revisit, segment):
    assert segment_of_deal(stage, "closed", TODAY - timedelta(days=age), revisit, TODAY) == segment


def test_a_stage_the_workspace_added_counts_as_active_when_open():
    assert segment_of_deal("custom_stage", "active", TODAY, None, TODAY) == "active"
    assert segment_of_deal("custom_stage", "closed", TODAY, None, TODAY) is None


async def test_deals_and_backlog_join_the_list_and_leave_it(db_session):
    await deal_on(db_session, "active.com", "demo_done")
    await deal_on(db_session, "cold.com", "cold")
    await deal_on(db_session, "client.com", "closed_won")
    _, flagged = await deal_on(db_session, "flagged.com", "cold", do_not_target=True, do_not_target_reason="Asked us to stop")
    await deal_on(db_session, "junk.com", "new_stage_18", tags=["junk_marketing_lead"])
    await deal_on(db_session, "partner.com", "new_stage_18", motion_fit="M3")
    await deal_on(db_session, "nodomain.unknown", "demo_done")
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="approved.com", company_name="Approved", status="approved", research={}, research_history=[], routing_notes=[], backlog_at=NOW - timedelta(days=30)))
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="waiting.com", company_name="Waiting", status="pending_review", research={}, research_history=[], routing_notes=[]))
    await db_session.flush()

    tally = await watchlist.reconcile(db_session, NOW)

    rows = await watched(db_session)
    assert {domain: row.segment for domain, row in rows.items()} == {"active.com": "active", "cold.com": "warm", "client.com": "client", "approved.com": "hot"}
    assert tally["added"] == 4
    # Long-settled accounts are on the schedule, not hundreds of triggers on the first run.
    assert not any(row.trigger_reason for row in rows.values())
    assert await watchlist.reconcile(db_session, NOW) == {"added": 0, "moved": 0, "removed": 0}


async def test_every_account_is_watched_except_what_people_decided(db_session):
    """Rakesh, 4 Nov: no stage is left out. Owned with no deal is warm, nobody's is longtail; people's decisions stay out."""
    owner = await make_user(db_session, role="ae")
    await make_account(db_session, name="Owned", domain="owned.com", assigned_to_id=owner)
    await make_account(db_session, name="Nobody", domain="nobody.com")
    await make_account(db_session, name="Unfit", domain="unfit.com", account_status="not_a_fit")
    await make_account(db_session, name="Dnd", domain="dnd.com", account_status="DND")
    await make_account(db_session, name="Stop", domain="stop.com", disposition="do_not_target")
    await deal_on(db_session, "junk.com", "new_stage_18", tags=["junk_marketing_lead"])
    await deal_on(db_session, "quiet.com", "cold", keep_watching="no")
    await deal_on(db_session, "odd.com", "some_parked_stage")
    await db_session.flush()

    await watchlist.reconcile(db_session, NOW)

    rows = await watched(db_session)
    assert {domain: (row.segment, row.stage) for domain, row in rows.items()} == {
        "owned.com": ("warm", watchlist.NO_DEAL), "nobody.com": ("longtail", watchlist.NO_DEAL), "odd.com": ("longtail", "some_parked_stage"),
    }  # fmt: skip
    assert not any(row.trigger_reason for row in rows.values())  # joining the list isn't hundreds of checks at once


async def test_entering_a_watched_stage_is_a_trigger(db_session):
    _, deal = await deal_on(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)
    assert (await watched(db_session))["acme.com"].trigger_reason is None

    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(stage="reprospect"))
    await watchlist.reconcile(db_session, NOW)

    row = (await watched(db_session))["acme.com"]
    assert (row.segment, row.stage, row.trigger_reason, row.triggered_at) == ("hot", "reprospect", "entered_stage", NOW)


async def test_a_fresh_deal_is_a_trigger_and_an_mql_goes_to_the_gate(db_session):
    await deal_on(db_session, "fresh.com", "cold", entered=NOW - timedelta(days=1))
    await deal_on(db_session, "mql.com", "new_stage_18")
    await watchlist.reconcile(db_session, NOW)
    rows = await watched(db_session)
    assert rows["fresh.com"].trigger_reason == "entered_stage"
    assert rows["mql.com"].trigger_reason == "mql_gate"


async def test_moving_into_active_or_a_win_clears_high_intent(db_session):
    _, deal = await deal_on(db_session, "acme.com", "cold", high_intent=True)
    await watchlist.reconcile(db_session, NOW)
    db_session.add(IntentAlertRecord(idempotency_key="k", domain="acme.com", deal_id=deal, title="Hot", status="open", triggers=[], payload={}))
    await db_session.flush()

    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(stage="demo_done"))
    await watchlist.reconcile(db_session, NOW)

    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).high_intent is False
    assert (await db_session.scalar(select(IntentAlertRecord))).status == "resolved"
    assert (await watched(db_session))["acme.com"].segment == "active"


async def test_marking_do_not_target_takes_it_off_and_clears_the_badge(db_session):
    _, deal = await deal_on(db_session, "acme.com", "cold", high_intent=True)
    await watchlist.reconcile(db_session, NOW)

    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(do_not_target=True, do_not_target_reason="No"))
    await watchlist.reconcile(db_session, NOW)

    db_session.expire_all()
    assert "acme.com" not in await watched(db_session)
    assert (await db_session.get(DealRecord, deal)).high_intent is False


async def test_one_company_is_watched_once_through_its_most_urgent_deal(db_session):
    company, cold = await deal_on(db_session, "acme.com", "cold")
    live = await make_deal(db_session, company, name="Acme - Live", stage="demo_done", stage_entered_at=NOW - timedelta(days=20))
    await watchlist.reconcile(db_session, NOW)
    row = (await watched(db_session))["acme.com"]
    assert (row.deal_id, row.segment) == (live, "active")
    assert row.deal_id != cold


@pytest.mark.parametrize(
    ("segment", "days_ago", "weekday", "due"),
    [
        ("active", None, 3, True), ("active", None, 2, False), ("active", 2, 3, False), ("active", 3, 3, True), ("active", 10, 1, False),
        ("hot", None, 2, True), ("hot", 6, 2, False), ("hot", 7, 2, True),
        ("warm", 29, 2, False), ("warm", 30, 2, True),
        ("longtail", None, 3, True), ("longtail", 89, 2, False), ("longtail", 90, 2, True), ("client", None, 3, True), ("client", 89, 2, False), ("client", 90, 2, True),
    ],
)
def test_who_is_due(segment, days_ago, weekday, due):
    """Every segment has its turn: no stage is left out (Rakesh, 4 Nov)."""
    row = IntentWatchRecord(domain="a.com", segment=segment, last_checked_at=NOW - timedelta(days=days_ago) if days_ago is not None else None)
    settings = {"active_weekdays": [0, 3], "min_gap_active": 3, "min_gap_other": 7, "hot_every_days": 7, "warm_every_days": 30, "longtail_every_days": 90, "client_every_days": 90}
    assert schedule.is_due(row, settings, NOW, weekday) is due


def test_a_trigger_ignores_the_schedule_and_the_gaps():
    row = IntentWatchRecord(domain="a.com", segment="longtail", trigger_reason="crm_engagement", last_checked_at=NOW)
    assert schedule.is_due(row, {"active_weekdays": [], "min_gap_active": 3, "min_gap_other": 7, "hot_every_days": 7, "warm_every_days": 30}, NOW, 2) is True


async def test_longtail_and_client_checks_never_take_an_active_or_hot_accounts_place(db_session, studio):
    db_session.add_all([
        IntentWatchRecord(domain="longtail.com", segment="longtail", trigger_reason="crm_engagement", sweep_state={}),
        IntentWatchRecord(domain="client.com", segment="client", trigger_reason="champion_moved", sweep_state={}),
        IntentWatchRecord(domain="never.com", segment="longtail", sweep_state={}),
        IntentWatchRecord(domain="hot.com", segment="hot", last_checked_at=NOW - timedelta(days=8), sweep_state={}),
        IntentWatchRecord(domain="active.com", segment="active", last_checked_at=NOW - timedelta(days=4), sweep_state={}),
    ])  # fmt: skip
    await db_session.flush()

    settings = {**schedule.settings_of(await sourcing_settings.load(db_session)), "nightly_cap": 2, "batch_items": 25}
    await schedule.plan_tonight(db_session, settings, NOW, 3)

    assert {domain for domain, row in (await watched(db_session)).items() if row.queued_run_id} == {"active.com", "hot.com"}


async def test_tonights_plan_keeps_the_cap_and_order_and_batches(db_session, studio):
    for index in range(4):
        db_session.add(IntentWatchRecord(domain=f"warm{index}.com", segment="warm", sweep_state={}))
    db_session.add(IntentWatchRecord(domain="hot.com", segment="hot", sweep_state={}))
    db_session.add(IntentWatchRecord(domain="active.com", segment="active", sweep_state={}))
    db_session.add(IntentWatchRecord(domain="triggered.com", segment="warm", trigger_reason="manual", last_checked_at=NOW, sweep_state={}))
    db_session.add(IntentWatchRecord(domain="client.com", segment="client", sweep_state={}))
    await db_session.flush()

    settings = {**schedule.settings_of(await sourcing_settings.load(db_session)), "nightly_cap": 4, "batch_items": 2}
    assert await schedule.plan_tonight(db_session, settings, NOW, 3) == 3

    queued = list((await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "intent.tracking"))).all())
    by_mode = {run.request["mode"]: run for run in queued if run.request["mode"] == "event"}
    assert len(by_mode["event"].request["watch_ids"]) == 1
    rows = await watched(db_session)
    chosen = {domain for domain, row in rows.items() if row.queued_run_id}
    assert chosen == {"triggered.com", "active.com", "hot.com", "warm0.com"}
    # Overflow rolls to the next night, and nothing is queued twice.
    assert await schedule.plan_tonight(db_session, settings, NOW, 3) == 2
    assert {domain for domain, row in rows.items() if row.queued_run_id} >= {"warm1.com", "warm2.com", "warm3.com"}


async def test_the_plan_runs_once_a_night_only_when_on_and_allowed(db_session, monkeypatch):
    db_session.add(IntentWatchRecord(domain="hot.com", segment="hot", sweep_state={}))
    await db_session.flush()
    swept = []

    async def sweeper(session, now):
        swept.append(now)
        return 0

    four_la = datetime(2026, 10, 29, 11, 0)  # 04:00 in Los Angeles.
    assert await schedule.plan_if_due(db_session, four_la, allowed=True, sweep=sweeper) == 0  # Off by default.
    await set_intent(db_session, enabled=True)
    assert await schedule.plan_if_due(db_session, four_la, allowed=False, sweep=sweeper) == 0
    assert await schedule.plan_if_due(db_session, four_la - timedelta(minutes=1), allowed=True, sweep=sweeper) == 0
    assert await schedule.plan_if_due(db_session, four_la + timedelta(hours=5), allowed=True, sweep=sweeper) == 0  # Missed: waits for tomorrow.
    assert await schedule.plan_if_due(db_session, four_la, allowed=True, sweep=sweeper) == 1
    assert await schedule.plan_if_due(db_session, four_la + timedelta(minutes=1), allowed=True, sweep=sweeper) == 0
    assert len(swept) == 1


async def test_the_sweep_notices_engagement_after_its_first_look(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    deal = await make_deal(db_session, company, stage="cold", stage_entered_at=NOW - timedelta(days=30))
    person = await make_prospect(db_session, company, email_click_count=2)
    await watchlist.reconcile(db_session, NOW)

    assert await sweep.run(db_session, NOW) == 0  # The first sweep only records where things stand.
    assert (await db_session.scalars(select(IntentSignalRecord))).first() is None

    later = NOW + timedelta(days=1)
    await db_session.execute(update(ProspectRecord).where(ProspectRecord.id == person).values(email_click_count=5))
    await db_session.execute(text("INSERT INTO meetings (id, company_id, title, is_internal, manually_linked, attendees, created_at, updated_at, scheduled_at, status) VALUES (gen_random_uuid(), :c, 'Intro', false, false, '[{\"email\": \"dana@acme.com\"}]', :at, :at, :at, 'scheduled')"), {"c": company, "at": later - timedelta(hours=1)})
    assert await sweep.run(db_session, later) == 1

    signals = {signal.type: signal for signal in (await db_session.scalars(select(IntentSignalRecord))).all()}
    assert signals["email_click"].detail == "3 new email clicks" and signals["email_click"].source == "crm_engagement"
    assert signals["meeting"].detail == "Meeting logged: Intro" and signals["meeting"].deal_id == deal
    row = (await watched(db_session))["acme.com"]
    assert row.trigger_reason == "crm_engagement"
    # Nothing new since: no second trigger.
    row.trigger_reason = None
    await db_session.flush()
    assert await sweep.run(db_session, later + timedelta(days=1)) == 0


def test_a_trigger_older_than_a_week_stops_moving_the_account_up():
    settings = {"active_weekdays": [], "min_gap_active": 3, "min_gap_other": 7, "hot_every_days": 7, "warm_every_days": 30, "longtail_every_days": 90, "client_every_days": 90}
    fresh = IntentWatchRecord(domain="a.com", segment="warm", trigger_reason="recotap", triggered_at=NOW - timedelta(days=6), last_checked_at=NOW - timedelta(days=1))
    stale = IntentWatchRecord(domain="b.com", segment="warm", trigger_reason="recotap", triggered_at=NOW - timedelta(days=8), last_checked_at=NOW - timedelta(days=1))
    assert schedule.is_due(fresh, settings, NOW, 2) is True
    assert schedule.is_due(stale, settings, NOW, 2) is False  # waits for its 30 days
    assert schedule.order_key(fresh, NOW) < schedule.order_key(stale, NOW)


async def test_a_week_old_flag_stays_on_the_row_but_the_card_and_queue_dont_count_it(api, db_session):
    await deal_on(db_session, "old.com", "cold")
    await deal_on(db_session, "new.com", "cold")
    await deal_on(db_session, "broken.com", "cold")
    await watchlist.reconcile(db_session, NOW)
    rows = await watched(db_session)
    real_now = utc_now_naive()  # the card reads the clock
    rows["old.com"].trigger_reason, rows["old.com"].triggered_at = "recotap", real_now - timedelta(days=8)
    rows["new.com"].trigger_reason, rows["new.com"].triggered_at = "recotap", real_now - timedelta(days=1)
    rows["broken.com"].failed_checks, rows["broken.com"].last_failed_at = 2, real_now - timedelta(days=1)
    await db_session.flush()

    await watchlist.reconcile(db_session, real_now)

    rows = await watched(db_session)
    assert (rows["old.com"].trigger_reason, rows["new.com"].trigger_reason) == ("recotap", "recotap")  # nothing rewritten
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    view = (await api.get("/api/v2/intent/settings", headers=bearer(token_for(admin, role="admin")))).json()
    assert (view["triggered"], view["triggered_by"], view["stale_flags"], view["check_failing"]) == (1, {"recotap": 1}, 1, 1)


async def test_a_check_that_comes_back_without_a_result_counts_as_failing_and_a_good_one_clears_it(db_session, studio):
    await deal_on(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)

    await run_with(db_session, studio, results=[{"domain": "acme.com", "status": "error"}])
    await schedule.release_finished(db_session, NOW + timedelta(minutes=6))

    row = (await watched(db_session))["acme.com"]
    assert (row.failed_checks, row.queued_run_id) == (1, None)
    await run_with(db_session, studio, updated(domain="acme.com"))
    assert (await watched(db_session))["acme.com"].failed_checks == 0


async def test_the_sweep_never_flags_a_client(db_session):
    company = await make_account(db_session, name="Won", domain="won.com")
    await make_deal(db_session, company, stage="closed_won", stage_entered_at=NOW - timedelta(days=30))
    person = await make_prospect(db_session, company, email_click_count=1)
    await watchlist.reconcile(db_session, NOW)
    await sweep.run(db_session, NOW)
    await db_session.execute(update(ProspectRecord).where(ProspectRecord.id == person).values(email_click_count=4))

    assert await sweep.run(db_session, NOW + timedelta(days=1)) == 0  # clients aren't swept
    assert (await watched(db_session))["won.com"].trigger_reason is None  # spec 15.1: only a champion moving


async def test_the_payload_follows_the_contract(db_session, studio):
    ae = await make_user(db_session, role="ae", name="Ada AE")
    gone = await make_user(db_session, role="sdr", name="Gone SDR", is_active=False)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == company).values(intent_signals={"uploaded_signals": {"positive": [{"label": "Hiring", "value": "PS roles"}], "negative": [{"label": "Layoffs", "value": "CS"}]}}))
    deal = await make_deal(db_session, company, name="Acme - Beacon", stage="new_stage_18", stage_entered_at=NOW - timedelta(days=30), assigned_to_id=ae, sdr_id=gone)
    await make_prospect(db_session, company, first_name="Junior", last_name="Rep", title="Sales Rep", linkedin_url="https://linkedin.com/in/junior")
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", title="VP Professional Services", linkedin_url="https://linkedin.com/in/dana")
    await make_prospect(db_session, company, first_name="No", last_name="Link", title="VP Professional Services")
    await watchlist.reconcile(db_session, NOW)
    db_session.add(IntentSignalRecord(domain="acme.com", source="crm_engagement", type="email_click", detail="3 clicks", date="2026-10-29"))
    db_session.add(IntentSignalRecord(domain="acme.com", source="intent_agent", type="hiring", detail="Six roles"))
    await db_session.flush()

    run = await schedule.check_now(db_session, ae, domain_value="acme.com", company_id=company, company_name="Acme", deal_id=deal, sourcing_account_id=None, now=NOW)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)

    workflow_id, payload = next((workflow, sent) for workflow, sent in studio.started if workflow == INTENT_WORKFLOW)
    assert (payload["mode"], payload["batch_size"]) == ("event", 2)
    item = json.loads(payload["data"])["items"][0]
    assert (item["domain"], item["company"], item["watch_reason"], item["segment"], item["deal_id"], item["deal_stage"]) == ("acme.com", "Acme", "manual", "active", str(deal), "new_stage_18")
    assert item["owner"] == {"ae": "Ada AE", "sdr": "Gone SDR", "ae_active": True, "sdr_active": False}
    assert "+ Hiring: PS roles" in item["previous_signals"] and "- Layoffs: CS" in item["previous_signals"] and "+ hiring: Six roles" in item["previous_signals"]
    assert [person["name"] for person in item["contacts"]] == ["Dana Lee", "Junior Rep"]
    assert [signal["detail"] for signal in item["external_signals"]] == ["3 clicks"]
    assert item["events"] == [] and item["past_context"]["deals"][0]["name"] == "Acme - Beacon"


async def test_results_store_signals_and_score_once(db_session, studio):
    _, deal = await deal_on(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)

    run = await run_with(db_session, studio, updated(), counts={"items": 1, "checked": 1, "high_intent": 0, "errors": 0})

    assert run.status == "succeeded" and run.results == [{"domain": "acme.com", "status": "ok"}]
    assert (run.counts["checked"], run.counts["updated"], run.counts["partial"]) == (1, 1, False)
    db_session.expire_all()
    found = await db_session.get(DealRecord, deal)
    assert (found.intent_score, found.intent_trend) == (7, "rising")
    signals = {signal.polarity: signal for signal in (await db_session.scalars(select(IntentSignalRecord))).all()}
    assert signals["positive"].detail == "6 implementation roles" and signals["positive"].is_trigger is True and signals["negative"].type == "layoffs"
    row = (await watched(db_session))["acme.com"]
    assert (row.last_score, row.trigger_reason, row.queued_run_id, row.last_checked_at) == (7, None, None, NOW + timedelta(minutes=5))

    # The same result again changes nothing.
    from gtm.modules.intent import results

    assert (await results.apply(db_session, run, output(updated()), NOW))["updated"] == 0
    assert len((await db_session.scalars(select(IntentScoreRecord))).all()) == 1


async def test_an_account_that_errored_stays_due(db_session, studio):
    await deal_on(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)

    run = await run_with(db_session, studio, results=[{"domain": "acme.com", "status": "error"}])

    assert run.status == "succeeded"
    row = (await watched(db_session))["acme.com"]
    assert (row.last_checked_at, row.trigger_reason, row.queued_run_id) == (None, "manual", None)


async def test_a_failed_run_gives_its_accounts_back(db_session, studio):
    await deal_on(db_session, "acme.com", "cold")
    await watchlist.reconcile(db_session, NOW)
    run = await schedule.check_now(db_session, await make_user(db_session, role="ae"), domain_value="acme.com", company_id=None, company_name="Acme", deal_id=None, sourcing_account_id=None, now=NOW)
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    studio.finish(run.execution_id, {}, status="failed", error="No accounts checked")

    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    await db_session.refresh(run)

    assert (run.status, run.error) == ("failed", "No accounts checked")
    assert (await watched(db_session))["acme.com"].queued_run_id is None


async def test_a_high_trigger_sets_the_badge_and_the_owners_home(db_session, studio):
    ae = await make_user(db_session, role="ae", name="Ada AE")
    _, deal = await deal_on(db_session, "acme.com", "cold", assigned_to_id=ae)
    await watchlist.reconcile(db_session, NOW)

    run = await run_with(db_session, studio, updated(), trigger())

    assert run.counts["high_intent_alerts"] == 1
    db_session.expire_all()
    found = await db_session.get(DealRecord, deal)
    assert found.high_intent is True and found.high_intent_payload["title"] == "New VP of Implementation"
    mine = await alerts.mine(db_session, ae, TODAY)
    assert [alert.title for alert in mine] == ["New VP of Implementation"]
    assert mine[0].deal_name == "Acme - Beacon" and mine[0].why_now == "Started this week"
    assert [link.url for link in mine[0].evidence] == ["https://example.org/post"]
    assert mine[0].contacts[0].email == "dana@acme.com"

    await alerts.resolve(db_session, mine[0].id, ae, " Emailed ", NOW)
    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).high_intent is False
    assert await alerts.mine(db_session, ae, TODAY) == []


async def _card(session, deal_id):
    return next(card for card in (await board.board(session, DealFilters(), "UTC")).items if card.id == deal_id)


async def _speak_up(session):
    row = await notification_settings.load(session)
    row.intent_silent_mode = False
    await session.flush()


@pytest.mark.parametrize("kind", ["buying_signal", "deal_acceleration", "deal_risk", "champion_moved"])
async def test_a_new_alert_on_an_open_stage_blinks_with_its_kind(db_session, studio, kind):
    _, deal = await deal_on(db_session, "acme.com", "reprospect")
    await watchlist.reconcile(db_session, NOW)
    await _speak_up(db_session)
    alert = trigger()
    alert["alert"] = {**alert["alert"], "kind": kind}
    await run_with(db_session, studio, updated(), alert)
    db_session.expire_all()
    card = await _card(db_session, deal)
    assert (card.blinking, card.high_intent_kind, card.high_intent_title) == (True, kind, "New VP of Implementation")


async def test_an_alert_raised_in_silent_mode_stays_open_but_doesnt_blink(db_session, studio):
    ae = await make_user(db_session, role="ae")
    _, deal = await deal_on(db_session, "acme.com", "demo_done", assigned_to_id=ae)
    await watchlist.reconcile(db_session, NOW)
    await run_with(db_session, studio, updated(), trigger())
    db_session.expire_all()
    card = await _card(db_session, deal)
    assert (card.high_intent, card.blinking, card.high_intent_kind, card.high_intent_title) == (True, False, "buying_signal", "New VP of Implementation")
    assert [alert.silent for alert in await alerts.mine(db_session, ae, TODAY)] == [True]


async def test_snoozing_or_resolving_ends_the_blink(db_session, studio):
    ae = await make_user(db_session, role="ae")
    _, deal = await deal_on(db_session, "acme.com", "demo_done", assigned_to_id=ae)
    await watchlist.reconcile(db_session, NOW)
    await _speak_up(db_session)
    await run_with(db_session, studio, updated(), trigger())
    db_session.expire_all()
    alert_id = (await alerts.mine(db_session, ae, TODAY))[0].id
    await alerts.snooze(db_session, alert_id, date.today() + timedelta(days=7), date.today())
    db_session.expire_all()
    assert (await _card(db_session, deal)).blinking is False and (await alerts.for_deal(db_session, deal, date.today())).id == alert_id
    await alerts.snooze(db_session, alert_id, date.today() + timedelta(days=1), date.today())
    (await db_session.get(IntentAlertRecord, alert_id)).snoozed_until = date.today()
    await db_session.flush()
    assert (await _card(db_session, deal)).blinking is True
    await alerts.resolve(db_session, alert_id, ae, None, NOW)
    db_session.expire_all()
    card = await _card(db_session, deal)
    assert (card.high_intent, card.blinking, card.high_intent_title) == (False, False, None)


@pytest.mark.parametrize("stage", ["nurture", "cold", "closed_lost"])
async def test_a_closed_lane_blinks_too(db_session, studio, stage):
    _, deal = await deal_on(db_session, "acme.com", stage)
    await watchlist.reconcile(db_session, NOW)
    await _speak_up(db_session)
    await run_with(db_session, studio, updated(), trigger())
    db_session.expire_all()
    card = await _card(db_session, deal)
    assert (card.high_intent, card.blinking) == (True, True)


async def test_the_alert_behind_the_blinker_is_the_one_blinking(db_session, studio):
    ae = await make_user(db_session, role="ae")
    _, deal = await deal_on(db_session, "acme.com", "demo_done", assigned_to_id=ae)
    await watchlist.reconcile(db_session, NOW)
    await _speak_up(db_session)
    await run_with(db_session, studio, updated(), trigger())
    older = (await alerts.mine(db_session, ae, TODAY))[0].id
    db_session.add(IntentAlertRecord(domain="acme.com", deal_id=deal, kind="deal_risk", title="Newer but silent", silent=True, idempotency_key="later", status="open", payload={}, created_at=NOW + timedelta(hours=1)))
    await db_session.flush()
    assert (await alerts.for_deal(db_session, deal, TODAY)).id == older
    assert (await _card(db_session, deal)).high_intent_title == "New VP of Implementation"


async def test_an_alert_that_names_nobody_gets_the_accounts_people_and_never_a_do_not_contact(db_session, studio):
    company, deal = await deal_on(db_session, "acme.com", "demo_done")
    talked = await make_prospect(db_session, company, first_name="Bo", last_name="Reed", title="Manager", email="bo@acme.com")
    await add_activity(db_session, contact_id=talked, type="meeting", created_at=NOW)
    await make_prospect(db_session, company, first_name="Vi", last_name="Stone", title="VP of Implementation", email="vi@acme.com", phone="+15550100")
    await make_prospect(db_session, company, first_name="No", last_name="Mail", title="VP of Delivery", email="no@acme.com", do_not_contact=True)
    await make_prospect(db_session, company, first_name="Al", last_name="Other", title="Accountant", email="al@acme.com")
    await watchlist.reconcile(db_session, NOW)
    nobody = trigger()
    nobody["alert"] = {key: value for key, value in nobody["alert"].items() if key != "contacts"}
    await run_with(db_session, studio, updated(), nobody)
    db_session.expire_all()
    alert = await alerts.for_deal(db_session, deal, TODAY)
    assert [(person.name, person.email, person.phone) for person in alert.contacts] == [("Bo Reed", "bo@acme.com", None), ("Vi Stone", "vi@acme.com", "+15550100")]
    saved = await db_session.scalar(select(IntentAlertRecord).where(IntentAlertRecord.deal_id == deal))
    assert [person["name"] for person in saved.payload["contacts"]] == ["Bo Reed", "Vi Stone"]


async def test_the_people_the_agent_named_are_kept(db_session, studio):
    company, deal = await deal_on(db_session, "acme.com", "demo_done")
    await make_prospect(db_session, company, first_name="Vi", last_name="Stone", title="VP of Implementation", email="vi@acme.com")
    await watchlist.reconcile(db_session, NOW)
    await run_with(db_session, studio, updated(), trigger())
    db_session.expire_all()
    assert [person.name for person in (await alerts.for_deal(db_session, deal, TODAY)).contacts] == ["Dana Lee"]


async def test_an_older_alert_with_nobody_named_still_says_who_to_contact(db_session):
    company, deal = await deal_on(db_session, "acme.com", "demo_done")
    await make_prospect(db_session, company, first_name="Vi", last_name="Stone", title="Head of Onboarding", email="vi@acme.com")
    await link_stakeholder(db_session, deal, await make_prospect(db_session, company, first_name="Kim", last_name="Bell", email="kim@acme.com"))
    await make_prospect(db_session, company, first_name="Al", last_name="Other", email="al@acme.com")
    db_session.add(IntentAlertRecord(domain="acme.com", deal_id=deal, kind="deal_risk", title="Older", silent=True, idempotency_key="older", status="open", payload={"why_now": "Earlier"}, created_at=NOW))
    await db_session.flush()
    assert [person.name for person in (await alerts.for_deal(db_session, deal, TODAY)).contacts] == ["Vi Stone", "Kim Bell"]


async def test_a_hot_deal_with_no_active_owner_goes_on_the_action_items_card(db_session, studio):
    gone = await make_user(db_session, role="ae", is_active=False)
    await make_user(db_session, role="ae", name="Ada AE")
    await deal_on(db_session, "acme.com", "cold", assigned_to_id=gone)
    await watchlist.reconcile(db_session, NOW)

    await run_with(db_session, studio, updated(), trigger(notify="fallback"))

    items = await backlog.action_items(db_session, "sales", TODAY)
    assert [(item.kind, item.company_name, item.trigger) for item in items] == [("deal", "Acme - Beacon", "New VP of Implementation")]
    assert items[0].suggested_ae.name == "Ada AE" and items[0].alert_id
    assert await backlog.action_item_count(db_session, "sales", TODAY) == 1
    assert await backlog.action_item_count(db_session, "partner", TODAY) == 0

    await alerts.snooze(db_session, items[0].alert_id, date(2026, 11, 5), TODAY)
    assert await backlog.action_item_count(db_session, "sales", TODAY) == 0
    assert await backlog.action_item_count(db_session, "sales", date(2026, 11, 5)) == 1


async def test_a_backlog_account_gets_the_alert_itself(db_session, studio):
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="acme.com", company_name="Acme", status="approved", research={}, research_history=[], routing_notes=[], backlog_at=NOW - timedelta(days=30)))
    await db_session.flush()
    await watchlist.reconcile(db_session, NOW)

    await run_with(db_session, studio, updated(), trigger())

    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "acme.com"))
    assert (row.high_intent, row.intent, row.intent_trend) == (True, 7, "rising")
    assert (await backlog.action_items(db_session, "sales", TODAY))[0].trigger == "New VP of Implementation"


async def test_a_champion_who_moved_brings_the_new_company_in(db_session, studio):
    await deal_on(db_session, "acme.com", "closed_won", assigned_to_id=await make_user(db_session, role="ae"))
    await watchlist.reconcile(db_session, NOW)
    alert = {**trigger()["alert"], "kind": "champion_moved", "new_account": {"company": "NewCo", "domain": "https://www.newco.com", "person": "Dana Lee", "title": "VP Services"}}

    await run_with(db_session, studio, trigger(alert=alert, notify="annie"))

    company = await db_session.scalar(select(AccountRecord).where(AccountRecord.domain == "newco.com"))
    assert company.name == "NewCo"
    person = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.company_id == company.id))
    assert (person.first_name, person.last_name, person.title) == ("Dana", "Lee", "VP Services")
    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "newco.com"))
    assert (row.status, row.high_intent, row.company_id) == ("backlog", True, company.id)
    assert [item.domain for item in await backlog.action_items(db_session, "sales", TODAY)] == ["newco.com"]


async def test_the_mql_gate(db_session, studio):
    _, junk = await deal_on(db_session, "junk.com", "new_stage_18", tags=["q4"])
    _, partner = await deal_on(db_session, "partner.com", "new_stage_18")
    _, good = await deal_on(db_session, "good.com", "new_stage_18")
    await watchlist.reconcile(db_session, NOW)
    events = [
        {"event": "mql.qualified", "deal_id": str(junk), "motion_fit": "none", "verdict": "Non-target", "tier": "", "junk": True, "reason": "Student project"},
        {"event": "mql.qualified", "deal_id": str(partner), "motion_fit": "M3", "verdict": "Target", "tier": "B", "junk": False, "reason": "An SI", "route": "partnerships"},
        {"event": "mql.qualified", "deal_id": str(good), "motion_fit": "M2", "verdict": "Target", "tier": "A", "junk": False, "reason": "Fits"},
    ]

    run = await run_with(db_session, studio, *events)

    assert run.counts["mql_qualified"] == 3
    db_session.expire_all()
    found = await db_session.get(DealRecord, junk)
    assert found.tags == ["q4", "junk_marketing_lead"] and found.mql_reason == "Student project" and found.mql_qualified_at is not None
    assert (await db_session.get(DealRecord, good)).motion_fit == "M2"
    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "partner.com"))
    assert (row.section, row.motion, row.status, row.tier) == ("partner", "M3", "pending_review", "B")

    await watchlist.reconcile(db_session, NOW + timedelta(minutes=10))
    rows = await watched(db_session)
    assert "junk.com" not in rows and "partner.com" not in rows and rows["good.com"].segment == "active"

    # Qualified once: a later answer changes nothing. Taking the tag off tracks it again.
    from gtm.modules.intent import results

    assert (await results.apply(db_session, run, output(events[2] | {"motion_fit": "M1"}), NOW))["mql_qualified"] == 0
    await db_session.execute(update(DealRecord).where(DealRecord.id == junk).values(tags=["q4"]))
    await watchlist.reconcile(db_session, NOW + timedelta(minutes=11))
    assert "junk.com" in await watched(db_session)


async def test_check_now_starts_one_account_and_refuses_what_it_should(api, db_session, studio):
    sdr = await make_user(db_session, role="sdr")
    headers = bearer(token_for(sdr, "sdr"))
    _, deal = await deal_on(db_session, "acme.com", "cold")
    _, flagged = await deal_on(db_session, "flagged.com", "cold", do_not_target=True, do_not_target_reason="No")
    _, junk = await deal_on(db_session, "junk.com", "new_stage_18", tags=["junk_marketing_lead"])
    plain = await make_account(db_session, name="Plain", domain="plain.com")
    placeholder = await make_account(db_session, name="None", domain="none.unknown")

    started = await api.post("/api/v2/intent/check", json={"deal_id": str(deal)}, headers=headers)
    assert started.status_code == 202, started.text
    assert (await api.post("/api/v2/intent/check", json={"deal_id": str(deal)}, headers=headers)).status_code == 409  # Already going.
    assert (await api.post("/api/v2/intent/check", json={"deal_id": str(flagged)}, headers=headers)).status_code == 409
    assert (await api.post("/api/v2/intent/check", json={"deal_id": str(junk)}, headers=headers)).status_code == 409
    assert (await api.post("/api/v2/intent/check", json={"account_id": str(placeholder)}, headers=headers)).status_code == 422
    assert (await api.post("/api/v2/intent/check", json={}, headers=headers)).status_code == 422

    # An account off the watchlist gets its one check, then leaves the list.
    assert (await api.post("/api/v2/intent/check", json={"account_id": str(plain)}, headers=headers)).status_code == 202
    assert (await watched(db_session))["plain.com"].trigger_reason == "manual"
    await watchlist.reconcile(db_session, NOW)
    assert "plain.com" in await watched(db_session)


async def test_the_settings_and_alert_routes(api, db_session, studio):
    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae", name="Ada AE")
    manager = await make_user(db_session, role="sdr")
    db_session.add(UserPermissionRecord(user_id=manager, capability="manage_sourcing", allowed=True))
    await db_session.flush()
    _, deal = await deal_on(db_session, "acme.com", "cold", assigned_to_id=ae)
    await watchlist.reconcile(db_session, NOW)
    await run_with(db_session, studio, trigger())

    assert (await api.get("/api/v2/intent/settings", headers=bearer(token_for(ae, "ae")))).status_code == 403
    view = (await api.get("/api/v2/intent/settings", headers=bearer(token_for(manager, "sdr")))).json()
    assert view["settings"]["enabled"] is False and view["settings"]["nightly_cap"] == 60 and view["segments"]["warm"] == 1
    saved = await api.put("/api/v2/intent/settings", json={"enabled": True, "nightly_cap": 30, "run_time": "03:30"}, headers=bearer(token_for(admin, "admin")))
    assert (saved.json()["settings"]["enabled"], saved.json()["settings"]["nightly_cap"], saved.json()["settings"]["run_time"]) == (True, 30, "03:30")
    assert (await api.put("/api/v2/intent/settings", json={"run_time": "25:00"}, headers=bearer(token_for(admin, "admin")))).status_code == 422
    assert (await api.put("/api/v2/intent/settings", json={"batch_items": 99}, headers=bearer(token_for(admin, "admin")))).status_code == 422

    headers = bearer(token_for(ae, "ae"))
    mine = (await api.get("/api/v2/intent/alerts/mine", headers=headers)).json()
    assert mine[0]["title"] == "New VP of Implementation"
    assert (await api.get(f"/api/v2/intent/deals/{deal}/alert", headers=headers)).json()["id"] == mine[0]["id"]
    board = (await api.get("/api/v2/deals", params={"high_intent": True}, headers=headers)).json()
    assert [(card["name"], card["high_intent"], card["high_intent_title"]) for card in board["items"]] == [("Acme - Beacon", True, "New VP of Implementation")]
    assert (await api.post(f"/api/v2/intent/alerts/{mine[0]['id']}/resolve", json={"note": "Done"}, headers=headers)).status_code == 204
    assert (await api.get("/api/v2/deals", params={"high_intent": True}, headers=headers)).json()["items"] == []
    assert (await api.get(f"/api/v2/intent/deals/{deal}/alert", headers=headers)).status_code == 404


async def _move(session, user_id, deal_id, **body):
    """Call the real stage-move route function with the classic session."""
    from types import SimpleNamespace

    from fastapi import BackgroundTasks

    from app.api.v1.endpoints.deals import DealStageMoveRequest, move_stage

    user = SimpleNamespace(id=user_id, role="admin", is_admin=True, name="Admin", email="admin@beacon.test")
    return await move_stage(deal_id, DealStageMoveRequest(**body), session, user, BackgroundTasks())


def _note(**fields: Any):
    from gtm.modules.deals.stage_notes import StageNoteIn

    return StageNoteIn(**{"note": "They went quiet after the pricing call last week.", "reason_category": "timing", "keep_watching": "yes", **fields})


@pytest.mark.parametrize("stage", ["closed_lost", "not_a_fit", "cold"])
async def test_leaving_the_pipeline_needs_a_reason(db_session, stage):
    from app.core.exceptions import ValidationError

    user = await make_user(db_session, role="admin")
    _, deal = await deal_on(db_session, "acme.com", "demo_done")
    with pytest.raises(ValidationError, match="needs a note"):
        await _move(db_session, user, deal, stage=stage)
    with pytest.raises(ValidationError, match="Pick a reason"):
        await _move(db_session, user, deal, stage=stage, stage_note=_note(reason_category=None))

    await _move(db_session, user, deal, stage=stage, stage_note=_note(reason_category="no_priority", note="Other projects are ahead of this one for now."))
    db_session.expire_all()
    found = await db_session.get(DealRecord, deal)
    assert found.stage == stage and found.qualification["close_reason"] == "no_priority"
    assert found.qualification["close_reason_detail"] == "Other projects are ahead of this one for now."


async def test_on_hold_gets_a_revisit_date(db_session):
    from app.core.exceptions import ValidationError

    user = await make_user(db_session, role="admin")
    _, deal = await deal_on(db_session, "acme.com", "demo_done")
    tomorrow = date.today() + timedelta(days=1)

    with pytest.raises(ValidationError, match="future"):
        await _move(db_session, user, deal, stage="on_hold", revisit_date=date.today(), stage_note=_note())
    await _move(db_session, user, deal, stage="on_hold", revisit_date=tomorrow, stage_note=_note())
    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).revisit_date == tomorrow

    await _move(db_session, user, deal, stage="demo_done")
    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).revisit_date is None

    # With no date, the workspace's window decides.
    await _move(db_session, user, deal, stage="on_hold", stage_note=_note())
    db_session.expire_all()
    found = (await db_session.get(DealRecord, deal)).revisit_date
    assert found is not None and 85 <= (found - date.today()).days <= 95


async def test_do_not_target_needs_a_reason_and_clears_when_worked_again(db_session):
    from app.core.exceptions import ValidationError

    user = await make_user(db_session, role="admin")
    _, deal = await deal_on(db_session, "acme.com", "demo_done")
    with pytest.raises(ValidationError, match="shouldn't be targeted"):
        await _move(db_session, user, deal, stage="cold", stage_note=_note(), do_not_target=True)
    with pytest.raises(ValidationError, match="leaves the pipeline"):
        await _move(db_session, user, deal, stage="poc_wip", do_not_target=True, do_not_target_reason="No")

    await _move(db_session, user, deal, stage="cold", stage_note=_note(keep_watching="no"), do_not_target=True, do_not_target_reason=" Asked us to stop ")
    db_session.expire_all()
    found = await db_session.get(DealRecord, deal)
    assert (found.do_not_target, found.do_not_target_reason) == (True, "Asked us to stop")

    await _move(db_session, user, deal, stage="not_a_fit", stage_note=_note(reason_category="not_a_fit", keep_watching="no"))
    db_session.expire_all()
    assert (await db_session.get(DealRecord, deal)).do_not_target is True

    await _move(db_session, user, deal, stage="demo_done")
    db_session.expire_all()
    found = await db_session.get(DealRecord, deal)
    assert (found.do_not_target, found.do_not_target_reason) == (False, None)


async def merged(session, winner_id, loser_id) -> dict:
    from app.models.company import Company
    from app.services.company_lifecycle import merge_companies

    winner, loser = await session.get(Company, winner_id), await session.get(Company, loser_id)
    moved = await merge_companies(session, winner, loser)
    await session.commit()
    return moved


async def test_a_merge_moves_the_losers_watch_row_to_the_winner_with_its_history(db_session):
    """Mobisy into Bizom, 5 Nov: nothing is left watching a merged-away account."""
    winner = await make_account(db_session, name="Bizom", domain="bizom.in")
    loser = await make_account(db_session, name="Mobisy", domain="mobisy.com")
    await db_session.flush()
    await watchlist.reconcile(db_session, NOW)
    await db_session.execute(delete(IntentWatchRecord).where(IntentWatchRecord.domain == "bizom.in"))
    await db_session.execute(update(IntentWatchRecord).where(IntentWatchRecord.domain == "mobisy.com").values(last_checked_at=NOW, last_score=72))
    await db_session.commit()

    assert (await merged(db_session, winner, loser))["intent_watch"] == 1

    [row] = (await watched(db_session)).values()
    assert (row.domain, row.company_id, row.company_name, row.last_score) == ("bizom.in", winner, "Bizom", 72)
    await watchlist.reconcile(db_session, NOW)
    assert list(await watched(db_session)) == ["bizom.in"]


async def test_a_merge_drops_the_losers_watch_row_when_the_winner_is_watched(db_session):
    winner = await make_account(db_session, name="Bizom", domain="bizom.in")
    loser = await make_account(db_session, name="Mobisy", domain="mobisy.com")
    await db_session.flush()
    await watchlist.reconcile(db_session, NOW)
    await db_session.commit()

    await merged(db_session, winner, loser)

    assert {domain: row.company_id for domain, row in (await watched(db_session)).items()} == {"bizom.in": winner}


async def test_a_backlog_row_on_a_deleted_account_doesnt_keep_it_watched(db_session):
    gone = await make_account(db_session, name="Gone", domain="gone.com")
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="gone.com", company_name="Gone", company_id=gone, status="approved", research={}, research_history=[], routing_notes=[], backlog_at=NOW))
    await db_session.flush()
    await watchlist.reconcile(db_session, NOW)
    assert "gone.com" in await watched(db_session)

    await db_session.execute(update(AccountRecord).where(AccountRecord.id == gone).values(deleted_at=NOW))
    await watchlist.reconcile(db_session, NOW)

    assert "gone.com" not in await watched(db_session)


def backlog_row(domain: str, name: str, company_id, status: str = "approved") -> SourcingAccountRecord:
    return SourcingAccountRecord(section="sales", motion="M1", domain=domain, company_name=name, company_id=company_id, status=status, research={}, research_history=[], routing_notes=[], backlog_at=NOW)


async def test_a_merge_moves_the_losers_backlog_row_to_the_winner(db_session):
    winner = await make_account(db_session, name="Bizom", domain="bizom.in")
    loser = await make_account(db_session, name="Mobisy", domain="mobisy.com")
    row = backlog_row("mobisy.com", "Mobisy", loser)
    db_session.add(row)
    await db_session.commit()

    assert (await merged(db_session, winner, loser))["sourcing_accounts"] == 1

    await db_session.refresh(row)
    assert (row.company_id, row.domain, row.company_name, row.status) == (winner, "bizom.in", "Bizom", "approved")
    await watchlist.reconcile(db_session, NOW)
    assert list(await watched(db_session)) == ["bizom.in"]  # watched once, through the row that followed


async def test_a_merge_keeps_the_winners_backlog_row_and_closes_the_losers_as_a_duplicate(db_session):
    winner = await make_account(db_session, name="Bizom", domain="bizom.in")
    loser = await make_account(db_session, name="Mobisy", domain="mobisy.com")
    kept, closed = backlog_row("bizom.in", "Bizom", winner), backlog_row("mobisy.com", "Mobisy", loser)
    db_session.add_all([kept, closed])
    await db_session.commit()

    await merged(db_session, winner, loser)

    await db_session.refresh(kept)
    await db_session.refresh(closed)
    assert (kept.status, kept.domain) == ("approved", "bizom.in")
    assert (closed.company_id, closed.status, closed.ignore_reason, closed.duplicate_of_id) == (winner, "ignored", "duplicate", winner)  # kept, not deleted
    await watchlist.reconcile(db_session, NOW)
    assert list(await watched(db_session)) == ["bizom.in"]


async def test_a_merge_keeps_the_losers_names_so_signals_still_find_the_winner(db_session):
    from gtm.modules.watchtower.accounts_match import load_accounts

    winner = await make_account(db_session, name="Bizom", domain="bizom.in")
    loser = await make_account(db_session, name="Mobisy", domain="mobisy.com")
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == winner).values(alternative_names=["Bizom Retail"]))
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == loser).values(alternative_names=["Mobisy Technologies", "bizom retail", "Bizom"]))
    await db_session.commit()

    await merged(db_session, winner, loser)

    account = await db_session.get(AccountRecord, winner, populate_existing=True)
    assert account.alternative_names == ["Bizom Retail", "Mobisy"]  # one per name as matching sees it ("Mobisy Technologies" is "Mobisy")
    accounts = await load_accounts(db_session)
    assert accounts.find(name="Mobisy").id == winner and accounts.find(name="Mobisy Technologies Pvt Ltd").id == winner
