"""Spec 31.18: older assigned accounts wait for Annie, M7 never takes them, intent still checks them, and only her Approve spends anything."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.migration import eligibility, estimates, older_review, service
from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_migration_studio import NOW, job, plan_of, queued_runs, rep_account, slots_wired, start, tick  # noqa: F401

OLD = datetime(2026, 6, 1)

@pytest.fixture(autouse=True)
def _batches_of_ten(monkeypatch, request):
    """Production sends one account per run. What these tests check is how a run of several behaves, which the code still handles."""
    if "one_account" not in request.node.name:
        monkeypatch.setattr("gtm.modules.migration.studio_jobs.PROSPECT_BATCH", 10)
        monkeypatch.setattr("gtm.modules.migration.older_review.PROSPECT_BATCH", 10)
        monkeypatch.setattr("gtm.modules.migration.studio_jobs.PROSPECT_RUNS_AT_ONCE", 3)
        monkeypatch.setattr("gtm.modules.migration.older_review.PROSPECT_RUNS_AT_ONCE", 3)
        monkeypatch.setattr("gtm.modules.migration.studio_jobs.INTENT_RUNS_AT_ONCE", 3)
        monkeypatch.setattr("gtm.modules.migration.studio_jobs.FAILED_IN_A_ROW", 3)



@pytest.fixture
def automatic(monkeypatch):
    """As in production, where runs nobody started by hand are allowed."""
    monkeypatch.setattr(older_review.queueing, "automatic_allowed", lambda: True)


async def _ready(session) -> Actor:
    """The folder's in and nobody's clicked Start prospecting, which is what running what Annie approved waits for."""
    admin = await start(session, go=False)
    folder = await job(session, "M2b")
    folder.status, folder.started_at, folder.finished_at = "done", NOW - timedelta(days=2), NOW - timedelta(days=2)
    await session.commit()
    return admin


async def _dated(session, company: uuid.UUID, created: datetime = OLD, sdr_assigned: datetime | None = None) -> None:
    await session.execute(text("UPDATE companies SET created_at = :created, sdr_assigned_at = :sdr WHERE id = :c"), {"created": created, "sdr": sdr_assigned, "c": company})


async def _older(session, name: str) -> tuple[uuid.UUID, uuid.UUID]:
    company, rep = await rep_account(session, name)
    await _dated(session, company)
    return company, rep


async def _ae_got_it(session, company: uuid.UUID, on: datetime) -> None:
    await session.execute(
        text("INSERT INTO audit_log (table_name, row_id, action, changes, occurred_at) VALUES ('companies', :c, 'update', CAST(:changes AS jsonb), :on)"),
        {"c": company, "changes": json.dumps({"assigned_to_id": {"from": None, "to": str(uuid.uuid4())}}), "on": on},
    )


async def _plan_again(session) -> None:
    """Something's changed, so M5 goes over it all again."""
    planning = await job(session, "M5")
    planning.status, planning.finished_at = "not_started", None
    await session.commit()
    await tick(session)


def _sent_to_m7(runs: list) -> set[str]:
    return {company for run in runs for company in run.request["company_ids"]}


def test_a_missing_date_counts_as_older():
    company = SimpleNamespace(id=uuid.uuid4(), created_at=None, sdr_id=None, sdr_assigned_at=None, assigned_to_id=None)
    recent = eligibility.recent_date(company, {})
    assert recent is None and eligibility._is_older(None, recent) is True


async def test_older_accounts_go_to_annie_and_m7_never_takes_them(db_session):
    await start(db_session)
    older, _ = await _older(db_session, "Older Co")
    just_before, _ = await rep_account(db_session, "Just Before")
    await _dated(db_session, just_before, datetime(2026, 8, 31, 23, 0))
    created_recently, _ = await rep_account(db_session, "Created Recently")
    await _dated(db_session, created_recently, datetime(2026, 9, 1))
    sdr_recently, _ = await rep_account(db_session, "SDR Recently")
    await _dated(db_session, sdr_recently, OLD, datetime(2026, 10, 2))
    # The AE's date is the audit trail's. A date left from an SDR who's gone counts for nothing.
    ae = await make_user(db_session, role="ae", name="The AE")
    ae_recently = await make_account(db_session, name="AE Recently", domain="ae-recently.com", assigned_to_id=ae)
    await _dated(db_session, ae_recently)
    await _ae_got_it(db_session, ae_recently, datetime(2026, 9, 15))
    ae_long_ago = await make_account(db_session, name="AE Long Ago", domain="ae-long-ago.com", assigned_to_id=ae)
    await _dated(db_session, ae_long_ago, OLD, datetime(2026, 10, 2))
    await _ae_got_it(db_session, ae_long_ago, datetime(2026, 7, 1))
    # A live deal runs whatever its dates. A Marketing lead counts as no deal.
    live = await make_account(db_session, name="Live Deal", domain="live-deal.com", assigned_to_id=ae)
    await make_deal(db_session, live, name="Live", stage="demo_done")
    await _dated(db_session, live)
    lead, _ = await rep_account(db_session, "Old Lead")
    await make_deal(db_session, lead, name="Lead", stage="new_stage_18")
    await _dated(db_session, lead)
    await db_session.commit()

    await tick(db_session)
    await tick(db_session)

    waiting = {older, just_before, ae_long_ago, lead}
    for company in waiting:
        assert (await plan_of(db_session, company)).status == eligibility.OLDER, company
    for company in (created_recently, sdr_recently, ae_recently, live):
        assert (await plan_of(db_session, company)).status != eligibility.OLDER, company
    assert _sent_to_m7(await queued_runs(db_session)).isdisjoint({str(company) for company in waiting})
    assert str(live) in _sent_to_m7(await queued_runs(db_session))
    planning = await job(db_session, "M5")
    assert planning.report["older_review"] == 4 and planning.report["eligible"] == 8 and planning.report["new"] == 4
    assert (await plan_of(db_session, older)).detail["recent_date"] == OLD.date().isoformat()


async def test_the_estimate_shows_them_on_their_own_line_with_what_they_would_cost(db_session):
    await start(db_session, go=False)
    older, _ = await _older(db_session, "Older Co")
    await make_prospect(db_session, older, first_name="Dana", title="VP Services", email=None, phone=None, linkedin_url=None)
    await rep_account(db_session, "Recent Co")
    await db_session.commit()
    await tick(db_session)

    view = await estimates.build(db_session, await db_session.get(MigrationSettingsRecord, 1))
    assert (view.part_1.accounts, view.part_1.new) == (1, 1)
    side = view.older_review
    assert (side.accounts, side.fill, side.contacts_with_gaps, side.directors_missing_phone) == (1, 1, 1, 1)
    assert side.moltsets_phone_tokens > 0 and side.moltsets_records == 400 and side.exa_searches == 6 and side.fullenrich_credits > 0
    assert view.export_31_oct["part_1"]["accounts"] == 312 and view.export_31_oct["older_review"]["accounts"] == 255
    # What M7 reports leaves it out too.
    prospecting = await job(db_session, "M7")
    assert prospecting.report["older_review"] == 1 and prospecting.report["new"] == 1 and prospecting.report["fill"] == 0


async def test_annies_view_has_high_intent_first_with_what_she_needs_to_decide(db_session):
    admin = await start(db_session, go=False)
    quiet, _ = await _older(db_session, "Quiet Co")
    scored, _ = await _older(db_session, "Scored Co")
    hot, _ = await _older(db_session, "Hot Co")
    put_off, _ = await _older(db_session, "Put Off Co")
    await make_prospect(db_session, hot, first_name="Dana", title="VP Services", email="dana@hot-co.com", phone=None, linkedin_url=None)
    await make_deal(db_session, hot, name="Inbound lead", stage="new_stage_18")
    for domain, company, score in (("hot-co.com", hot, 40), ("scored-co.com", scored, 80), ("put-off-co.com", put_off, 95)):
        db_session.add(IntentWatchRecord(domain=domain, company_name=domain, company_id=company, segment="warm", last_score=score, last_checked_at=NOW, sweep_state={}))
    for domain in ("hot-co.com", "put-off-co.com"):
        db_session.add(IntentAlertRecord(idempotency_key=f"{domain}:1", domain=domain, title="Hiring a head of services", triggers=[], payload={}, status="open", silent=True, created_at=NOW))
    db_session.add(IntentSignalRecord(domain="hot-co.com", polarity="positive", detail="Opened a services team", created_at=NOW))
    db_session.add(IntentSignalRecord(domain="hot-co.com", polarity="negative", detail="Froze hiring", created_at=NOW))
    await db_session.commit()
    await tick(db_session)
    await older_review.not_now(db_session, admin, put_off, date(2026, 12, 1), NOW)

    view = await older_review.listing(db_session, admin, NOW.date())

    assert [item.company for item in view.items] == ["Hot Co", "Scored Co", "Quiet Co", "Put Off Co"]
    first = view.items[0]
    assert first.high_intent is True and first.intent_title == "Hiring a head of services" and first.signals == ["Opened a services team"] and first.intent_score == 40
    assert first.sdr == "Hot Co rep" and first.recent_date == OLD.date() and first.mode == "fill"
    assert (first.contacts, first.missing_emails, first.missing_phones, first.missing_linkedin) == (1, 0, 1, 1)
    assert [(deal.name, deal.stage) for deal in first.deals] == [("Inbound lead", "new_stage_18")]
    assert view.items[-1].status == eligibility.NOT_NOW and view.items[-1].revisit_on == date(2026, 12, 1)
    # Once its day comes it's back with the rest.
    later = await older_review.listing(db_session, admin, date(2026, 12, 2))
    assert [item.company for item in later.items][:2] == ["Put Off Co", "Hot Co"]


async def test_with_nothing_waiting_the_view_is_empty(db_session):
    admin = await start(db_session, go=False)
    assert (await older_review.listing(db_session, admin, NOW.date())).items == []


async def test_only_someone_who_reviews_sales_accounts_can_see_or_decide(db_session):
    await start(db_session, go=False)
    company, rep = await _older(db_session, "Older Co")
    await db_session.commit()
    await tick(db_session)
    outsider = Actor(user_id=rep, email="rep@beacon.li", name="A rep", role="ae")
    for attempt in (
        older_review.listing(db_session, outsider, NOW.date()),
        older_review.approve(db_session, outsider, [company], NOW),
        older_review.not_now(db_session, outsider, company, date(2026, 12, 1), NOW),
        older_review.drop(db_session, outsider, company, NOW),
    ):
        with pytest.raises(Forbidden):
            await attempt


async def test_approve_runs_it_through_the_normal_flow_with_no_start_button(db_session, automatic):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Older Co")
    other, _ = await _older(db_session, "Other Co")
    await db_session.commit()
    await tick(db_session)
    assert await queued_runs(db_session) == []

    result = await older_review.approve(db_session, admin, [company], NOW)
    assert (result.approved, result.nothing_to_do) == (1, 0) and (await plan_of(db_session, company)).reviewed_by_id == admin.user_id
    await tick(db_session)

    runs = await queued_runs(db_session)
    assert len(runs) == 1 and runs[0].request["older_review"] is True and runs[0].request["accounts"] == [{"company_id": str(company), "mode": "new"}]
    assert (await plan_of(db_session, company)).status == eligibility.QUEUED and (await plan_of(db_session, other)).status == eligibility.OLDER
    assert (await job(db_session, "M7")).status == "dry_run_done"
    # And it isn't sent twice.
    await tick(db_session)
    assert len(await queued_runs(db_session)) == 1
    with pytest.raises(NotFound):
        await older_review.approve(db_session, admin, [company], NOW)


async def test_what_was_approved_waits_outside_production_and_while_a_budget_is_reached_or_m7_is_stopped(db_session, monkeypatch):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Older Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [company], NOW)
    await tick(db_session)
    assert await queued_runs(db_session) == [] and (await plan_of(db_session, company)).status == eligibility.APPROVED

    monkeypatch.setattr(older_review.queueing, "automatic_allowed", lambda: True)
    monkeypatch.setattr(older_review.guards, "out_of_room", _says_no)
    await tick(db_session)
    assert await queued_runs(db_session) == []

    monkeypatch.undo()
    monkeypatch.setattr(older_review.queueing, "automatic_allowed", lambda: True)
    prospecting = await job(db_session, "M7")
    prospecting.status = "stopped"
    await db_session.commit()
    await older_review.run_approved(db_session, await db_session.get(MigrationSettingsRecord, 1), NOW)
    assert await queued_runs(db_session) == []

    prospecting.status = "dry_run_done"
    await db_session.commit()
    await older_review.run_approved(db_session, await db_session.get(MigrationSettingsRecord, 1), NOW)
    assert len(await queued_runs(db_session)) == 1


async def _says_no(*_args):
    return "Exa: at the budget."


async def test_an_abnormal_run_annie_approved_stops_m7_and_the_rest_of_hers(db_session, automatic):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Older Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [company], NOW)
    await tick(db_session)
    run = (await queued_runs(db_session))[0]
    run.status, run.ended_at, run.usage, run.counts = "succeeded", NOW, {"heyreach_actions": 1}, {"accounts_done": [str(company)]}
    next_one, _ = await _older(db_session, "Next Co")
    await db_session.commit()
    await _plan_again(db_session)
    assert (await job(db_session, "M7")).status == "stopped"
    await older_review.approve(db_session, admin, [next_one], NOW)
    await tick(db_session)
    assert len(await queued_runs(db_session)) == 1 and (await plan_of(db_session, next_one)).status == eligibility.APPROVED


async def test_a_failed_approved_account_retries_as_approved_and_needs_no_start_button(db_session, automatic):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Older Co")
    await db_session.commit()
    await tick(db_session)
    await older_review.approve(db_session, admin, [company], NOW)
    await tick(db_session)
    run = (await queued_runs(db_session))[0]
    run.status, run.ended_at, run.error, run.counts = "failed", NOW, "Studio fell over", {}
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, company)).status == eligibility.FAILED
    await service.retry_account(db_session, admin, company, NOW)
    assert (await plan_of(db_session, company)).status == eligibility.APPROVED
    assert (await job(db_session, "M7")).status == "dry_run_done"


async def test_an_account_with_nothing_to_look_up_has_nothing_to_run(db_session, automatic):
    admin = await _ready(db_session)
    company, _ = await _older(db_session, "Complete Co")
    for name in ("One", "Two", "Three"):
        await make_prospect(db_session, company, first_name=name, title="VP Services", email=f"{name.lower()}@complete-co.com", phone="+15550100", linkedin_url=f"https://linkedin.com/in/{name.lower()}")
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, company)).mode == "skip" and (await plan_of(db_session, company)).status == eligibility.OLDER

    result = await older_review.approve(db_session, admin, [company], NOW)
    assert (result.approved, result.nothing_to_do) == (0, 1)
    await _plan_again(db_session)
    assert (await plan_of(db_session, company)).status == eligibility.DONE and await queued_runs(db_session) == []


async def test_not_now_keeps_it_in_the_view_and_drop_takes_it_off_the_reps_list_and_neither_spends(db_session, automatic):
    admin = await _ready(db_session)
    later, _ = await _older(db_session, "Later Co")
    dropped, rep = await _older(db_session, "Dropped Co")
    ae = await make_user(db_session, role="ae", name="Dropped AE")
    someone_else = await make_user(db_session, role="sdr", name="Someone Else")
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae, assigned_rep = 'Dropped AE', sdr_name = 'Dropped Co rep' WHERE id = :c"), {"ae": ae, "c": dropped})
    await _dated(db_session, dropped)
    await db_session.execute(text("DELETE FROM audit_log WHERE row_id = :c"), {"c": dropped})
    followed = await make_prospect(db_session, dropped, first_name="Followed", title="VP Services", email="followed@dropped-co.com", sdr_id=rep, assigned_to_id=ae)
    split = await make_prospect(db_session, dropped, first_name="Split", title="VP Services", email="split@dropped-co.com", sdr_id=someone_else)
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, dropped)).status == eligibility.OLDER

    with pytest.raises(Unprocessable):
        await older_review.not_now(db_session, admin, later, NOW.date(), NOW)
    await older_review.not_now(db_session, admin, later, date(2026, 12, 1), NOW)
    await older_review.drop(db_session, admin, dropped, NOW)

    plan = await plan_of(db_session, dropped)
    assert plan.status == eligibility.DROPPED and plan.detail["dropped_owners"] == {"ae": str(ae), "sdr": str(rep)}
    company = await db_session.scalar(select(AccountRecord).where(AccountRecord.id == dropped).execution_options(populate_existing=True))
    assert company is not None and company.deleted_at is None and company.assigned_to_id is None and company.sdr_id is None
    people = {row.id: row for row in (await db_session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == dropped).execution_options(populate_existing=True))).all()}
    assert people[followed].sdr_id is None and people[followed].assigned_to_id is None and people[split].sdr_id == someone_else
    assert [item.company for item in (await older_review.listing(db_session, admin, NOW.date())).items] == ["Later Co"]
    with pytest.raises(NotFound):
        await older_review.drop(db_session, admin, dropped, NOW)

    # Going over it all again changes nothing she's decided, and neither has been anywhere near Studio.
    await _plan_again(db_session)
    assert (await plan_of(db_session, later)).status == eligibility.NOT_NOW and (await plan_of(db_session, later)).revisit_on == date(2026, 12, 1)
    assert (await plan_of(db_session, dropped)).status == eligibility.DROPPED
    assert await queued_runs(db_session) == []


async def test_a_live_deal_or_a_new_rep_takes_it_out_of_the_review(db_session):
    admin = await start(db_session, go=False)
    gets_deal, _ = await _older(db_session, "Gets Deal")
    put_off, _ = await _older(db_session, "Put Off")
    gets_rep, _ = await _older(db_session, "Gets Rep")
    await db_session.commit()
    await tick(db_session)
    await older_review.not_now(db_session, admin, put_off, date(2026, 12, 1), NOW)
    await make_deal(db_session, gets_deal, name="Demo", stage="demo_scheduled")
    await make_deal(db_session, put_off, name="Demo too", stage="demo_done")
    await _dated(db_session, gets_rep, OLD, datetime(2026, 10, 20))
    await db_session.commit()
    await _plan_again(db_session)
    for company in (gets_deal, put_off, gets_rep):
        plan = await plan_of(db_session, company)
        assert plan.status == eligibility.PLANNED and "older_review" not in plan.detail, company


async def test_intent_checks_them_after_agency_outside_the_baselines_cap(db_session):
    await start(db_session)
    agency_user = await make_user(db_session, role="agency", name="Agency")
    await make_account(db_session, name="Agency Co", domain="agency-co.com", assigned_to_id=agency_user)
    older, _ = await _older(db_session, "Older Co")
    await db_session.commit()
    await tick(db_session)
    await tick(db_session)
    watch = await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "older-co.com"))
    assert watch is not None and watch.company_id == older and watch.queued_run_id is not None
    runs = await queued_runs(db_session, "M6")
    agency_runs = [run for run in runs if run.request.get("agency")]
    older_runs = [run for run in runs if run.id == watch.queued_run_id]
    assert agency_runs and older_runs and agency_runs[0].queued_at < older_runs[0].queued_at
    assert (await job(db_session, "M6")).status in ("running", "done") and (await job(db_session, "M6")).cursor.get("baseline_sent", 0) == 0


async def test_the_routes(api, db_session):
    await start(db_session, go=False)
    company, _ = await _older(db_session, "Older Co")
    admin = await make_user(db_session, role="admin", name="An admin")
    rep = await make_user(db_session, role="ae", name="A rep")
    await db_session.commit()
    await tick(db_session)
    as_admin, as_rep = bearer(token_for(admin, "admin")), bearer(token_for(rep, "ae"))
    assert (await api.get("/api/v2/migration/older-accounts", headers=as_rep)).status_code == 403
    found = await api.get("/api/v2/migration/older-accounts", headers=as_admin)
    assert found.status_code == 200 and [item["company"] for item in found.json()["items"]] == ["Older Co"]
    assert (await api.post(f"/api/v2/migration/older-accounts/{company}/not-now", json={"on": str(NOW.date())}, headers=as_admin)).status_code == 422
    assert (await api.post(f"/api/v2/migration/older-accounts/{company}/not-now", json={"on": str(utc_now_naive().date() + timedelta(days=30))}, headers=as_admin)).status_code == 204
    approved = await api.post("/api/v2/migration/older-accounts/approve", json={"company_ids": [str(company)]}, headers=as_admin)
    assert approved.status_code == 200 and approved.json() == {"approved": 1, "nothing_to_do": 0}
