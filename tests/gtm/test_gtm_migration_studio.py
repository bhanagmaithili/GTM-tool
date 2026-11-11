"""M6 to M8 and the credit guards (spec 31.7 to 31.10), against a fake Studio. Nothing here is the real contract: it's the one the plan proposed."""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from app.tasks.sourcing import sync_assignments
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.migration import agency, guards, runner, service, studio_jobs, unknown_domains
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import MigrationSettingsChange, SnapshotConfirm
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.prospect_runs import batches
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import backlog, results, review, runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.migration_helpers import everything_started
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents

NOW = datetime(2026, 11, 1, 22, 0)


@pytest.fixture(autouse=True)
async def old_token_counts_still_count(db_session):
    """These tests run on a clock of their own, so a count reported "then" is not too old to go by (the real rule: gtm/modules/enrichment/providers.phone_tokens)."""
    from gtm.modules.enrichment.models import EnrichmentSettingsRecord

    db_session.add(EnrichmentSettingsRecord(id=1, provider_order={}, blocked={}, alert_emails=[], tokens_stale_hours=1_000_000))
    await db_session.flush()
PROSPECTING = "prospecting"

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



@pytest.fixture(autouse=True)
async def slots_wired(db_session):
    """Each workflow has its webhook, as it will once someone pastes them in."""
    await db_session.execute(text("UPDATE studio_job_slots SET studio_id = coalesce(studio_id, key), enabled = true, webhook_sealed = 'https://external.beacon.li/api/v1/webhook/' || key || '/runWorkflow?apiKey=k' WHERE key IN ('prospecting', 'intent.tracking', 'sourcing.research')"))
    await db_session.commit()


class NoInstantly:
    async def campaigns(self) -> list[dict[str, Any]]:
        return []

    async def leads(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return [], None

    async def emails(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return [], None


def sessions_of(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


async def tick(session, when: datetime = NOW) -> dict[str, Any]:
    return await runner.tick(sessions_of(session), NoInstantly(), when)


async def rakesh(session) -> Actor:
    user = await make_user(session, role="admin", name="Rakesh V", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="rakesh@beacon.li", name="Rakesh V", role="admin")


async def start(session, *, go: bool = True) -> Actor:
    admin = await rakesh(session)
    await service.confirm_snapshot(session, admin, SnapshotConfirm(note="Backup"), NOW)
    await service.change_settings(session, admin, MigrationSettingsChange(merge_stop_percent=100), NOW)
    if go:
        await everything_started(session, admin, NOW)
    return admin


async def job(session, key: str) -> MigrationJobRecord:
    return await session.get(MigrationJobRecord, key, populate_existing=True)


async def rep_account(session, name: str, *, role: str = "sdr") -> tuple[uuid.UUID, uuid.UUID]:
    rep = await make_user(session, role=role, name=f"{name} rep")
    company = await make_account(session, name=name, domain=f"{name.lower().replace(' ', '-')}.com", sdr_id=rep)
    return company, rep


async def queued_runs(session, key: str = "M7") -> list[StudioRunRecord]:
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["migration_job"].astext == key).order_by(StudioRunRecord.queued_at))).all())


async def plan_of(session, company: uuid.UUID) -> MigrationAccountPlanRecord | None:
    return await session.get(MigrationAccountPlanRecord, company, populate_existing=True)


async def end_with(session, studio: FakeStudio, run: StudioRunRecord, output: dict[str, Any], *, status: str = "succeeded", error: str | None = None, when: datetime = NOW) -> None:
    await results.receive(session, {"workflow": "test", "crm_run_id": str(run.id), "status": status, "output": json.dumps(output), "error": error}, when)


def person_out(first: str, *, email: str | None = None, **fields: Any) -> dict[str, Any]:
    return {"action": "create", "contact_id": None, "first_name": first, "last_name": "Found", "title": "VP Services", "linkedin_url": f"https://linkedin.com/in/{first.lower()}-{uuid.uuid4().hex[:6]}", "email": email or f"{first.lower()}.{uuid.uuid4().hex[:6]}@found.example", "email_grade": "A", "email_source": "moltsets", "buying_role": "economic_buyer", "persona_match": "core", **fields}


# Before the click


async def test_nothing_goes_to_studio_until_rakesh_says_so_and_each_job_shows_what_it_would_do(db_session):
    admin = await start(db_session, go=False)
    await rep_account(db_session, "Eligible Co")
    agency_user = await make_user(db_session, role="agency", name="Agency")
    await make_account(db_session, name="Agency Co", domain="agency-co.com", assigned_to_id=agency_user)
    await make_account(db_session, name="No Domain", domain="no-domain.unknown")
    await db_session.commit()
    await tick(db_session)
    await tick(db_session)
    m6, m7, m8 = await job(db_session, "M6"), await job(db_session, "M7"), await job(db_session, "M8")
    assert (m6.status, m7.status, m8.status) == ("dry_run_done", "dry_run_done", "dry_run_done")
    assert m6.report["agency"] == 1 and m7.report["new"] == 1 and m8.report["unknown_domains"] == 1
    assert await queued_runs(db_session, "M6") == [] and await queued_runs(db_session, "M7") == [] and await queued_runs(db_session, "M8") == []
    await everything_started(db_session, admin, NOW)
    await tick(db_session)
    assert (await job(db_session, "M7")).status == "running" and len(await queued_runs(db_session, "M7")) == 1


async def test_only_rakesh_can_click_it(db_session):
    admin = await start(db_session, go=False)
    other = Actor(user_id=admin.user_id, email="annie@beacon.li", name="Annie", role="admin")
    with pytest.raises(Forbidden, match="Rakesh"):
        await service.start_run(db_session, other, "intent", NOW)


# M7


async def test_production_sends_one_account_per_run_nine_at_a_time(db_session):
    await start(db_session)
    for number in range(12):
        await rep_account(db_session, f"Single {number}")
    await db_session.commit()
    await tick(db_session)
    assert [len(run.request["accounts"]) for run in await queued_runs(db_session)] == [1] * 9
    assert (await job(db_session, "M7")).counts["accounts_queued"] == 9


async def test_ten_accounts_to_a_run_three_runs_at_a_time(db_session):
    await start(db_session)
    companies = [(await rep_account(db_session, f"Bulk {number}"))[0] for number in range(35)]
    await db_session.commit()
    await tick(db_session)
    made = await queued_runs(db_session)
    assert [len(run.request["accounts"]) for run in made] == [10, 10, 10]
    assert (await job(db_session, "M7")).counts["accounts_queued"] == 30
    await tick(db_session, NOW + timedelta(minutes=2))
    assert len(await queued_runs(db_session)) == 3  # Three are still going.
    states = [(await plan_of(db_session, company)).status for company in companies]
    assert states.count("queued") == 30 and states.count("planned") == 5


async def test_what_studio_is_told_for_each_mode_and_what_comes_back(db_session):
    await start(db_session)
    thin, _ = await rep_account(db_session, "Thin Co")
    gaps, _ = await rep_account(db_session, "Gaps Co")
    buyer = await make_prospect(db_session, gaps, first_name="Bee", title="VP Services", email="bee@gaps-co.com", prospect_status="ready", buying_role="economic_buyer", persona_match="core")
    await make_prospect(db_session, gaps, first_name="Cee", title="Director Implementation", email="cee@gaps-co.com", phone="+1", prospect_status="ready", buying_role="champion", persona_match="core")
    await make_prospect(db_session, gaps, first_name="Dee", title="Implementation Manager", prospect_status="ready", buying_role="adjacent", persona_match="core", email=None)
    deal_co, _ = await rep_account(db_session, "Deal Co")
    await make_deal(db_session, deal_co, name="Any", stage="closed_won")
    await db_session.commit()
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    assert len(studio.started) == 1
    sent = json.loads(studio.started[0][1]["data"])
    by_name = {item["company_name"]: item for item in sent["accounts"]}
    assert set(by_name) == {"Thin Co", "Gaps Co"}  # A closed-won account never goes.
    assert by_name["Thin Co"]["mode"] == "new" and by_name["Thin Co"]["existing_contacts"] == [] and "contacts" not in by_name["Thin Co"]
    # Enrichment lists who's missing something and what, and nothing that's filled gets looked up (spec 31.17).
    assert by_name["Gaps Co"]["mode"] == "enrich"
    assert {item["name"]: item["missing"] for item in by_name["Gaps Co"]["contacts"]} == {"Bee Lee": ["phone", "linkedin_url"], "Cee Lee": ["linkedin_url"], "Dee Lee": ["email", "linkedin_url"]}
    assert sent["limits"]["exa_per_account"] == 6 and sent["crm_run_id"]

    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {
        "accounts": [
            {"company_id": str(thin), "contacts": [person_out("Newt")], "usage": {"moltsets_records": 20, "exa_searches": 2}},
            {"company_id": str(gaps), "contacts": [{"action": "update", "contact_id": str(buyer), "first_name": "Bee", "last_name": "Lee", "phone": "+1 777", "phone_type": "mobile", "phone_source": "moltsets"}]},
        ],
        "usage": {"moltsets_records": 25, "moltsets_phone_tokens": 1, "exa_searches": 3, "heyreach_actions": 0},
    })  # fmt: skip
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await plan_of(db_session, thin)).status == "done" and (await plan_of(db_session, gaps)).status == "done"
    assert await db_session.scalar(select(ProspectRecord.id).where(ProspectRecord.company_id == thin, ProspectRecord.first_name == "Newt"))
    assert (await db_session.get(ProspectRecord, buyer, populate_existing=True)).phone == "+1 777"
    state = await job(db_session, "M7")
    assert state.credits == {"moltsets_records": 25, "moltsets_phone_tokens": 1, "exa_searches": 3}
    assert state.status == "done"
    # Thin accounts wait in Annie's queue. Hundreds of emails about them wouldn't help anyone.
    assert (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "contacts.thin"))).all() == []


async def test_an_account_left_out_of_the_result_fails_on_its_own_and_can_be_retried(db_session):
    admin = await start(db_session)
    found, _ = await rep_account(db_session, "Found Co")
    lost, _ = await rep_account(db_session, "Lost Co")
    await db_session.commit()
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {"accounts": [{"company_id": str(found), "contacts": []}], "usage": {}})
    await tick(db_session, NOW + timedelta(minutes=3))
    row = await plan_of(db_session, lost)
    assert row.status == "failed" and "didn't include" in row.error and (await plan_of(db_session, found)).status == "done"
    view = await service.overview(db_session, admin)
    assert [item.company for item in view.failed_accounts] == ["Lost Co"]
    await service.retry_account(db_session, admin, lost, NOW)
    assert (await plan_of(db_session, lost)).status == "planned"
    await tick(db_session, NOW + timedelta(minutes=5))
    assert (await plan_of(db_session, lost)).status == "queued"


# The guards


async def _used(session, **usage: Any) -> None:
    session.add(StudioRunRecord(id=uuid.uuid4(), job_slot=PROSPECTING, status="succeeded", is_test=False, queued_at=NOW, ended_at=NOW, counts={}, skipped=[], request={}, usage=usage))
    await session.flush()


async def test_a_budget_pauses_the_job_and_it_carries_on_when_the_window_allows(db_session):
    await start(db_session)
    await rep_account(db_session, "Waits Co")
    await _used(db_session, moltsets_records=12_000)
    await db_session.commit()
    await tick(db_session)
    state = await job(db_session, "M7")
    assert state.status == "paused_budget" and "12000 records" in state.stop_reason and await queued_runs(db_session) == []
    await tick(db_session, NOW + timedelta(hours=5, minutes=1))
    state = await job(db_session, "M7")
    assert state.status == "running" and state.stop_reason is None and len(await queued_runs(db_session)) == 1


async def test_exa_and_fullenrich_per_day_pause_it_and_phone_tokens_at_the_floor_do_not(db_session):
    admin = await start(db_session, go=False)
    state = await service.settings_of(db_session)
    await _used(db_session, fullenrich_credits=5_000)
    assert "FullEnrich: 5000 credits" in await guards.out_of_room(db_session, state, NOW)
    await _used(db_session, exa_searches=2_000)
    assert "Exa" in await guards.out_of_room(db_session, state, NOW)
    later = NOW + timedelta(days=1, minutes=1)
    assert await guards.out_of_room(db_session, state, later) is None
    await _used(db_session, moltsets_tokens_left=9)
    # Phone tokens at or below the floor don't hold anything back: phones go to Apollo (11 Nov, Rakesh: no top-up).
    assert await guards.out_of_room(db_session, state, later) is None


async def test_the_token_guard_reads_each_accounts_figure_and_takes_the_lowest(db_session):
    await start(db_session)
    companies = [(await rep_account(db_session, f"Tokens {number}"))[0] for number in range(31)]
    await db_session.commit()
    await tick(db_session)
    first = await queued_runs(db_session)
    assert len(first) == 3 and await guards.tokens_left(db_session) is None
    wanted = first[0].request["company_ids"]
    # Studio's total can say nothing, and an earlier account's figure is higher than a later one's.
    await end_with(db_session, FakeStudio(), first[0], {"accounts": [{"company_id": company, "contacts": [], "usage": {"moltsets_tokens_left": 40 - position * 4}} for position, company in enumerate(wanted)], "usage": {"moltsets_records": 10}})
    await db_session.commit()
    assert await guards.tokens_left(db_session) == 4
    await tick(db_session)
    state = await job(db_session, "M7")
    # Tokens at 4, under the floor of 10: the job keeps going, and what it sends next says skip_phone_lookup.
    assert state.status == "running" and state.stop_reason is None and len(await queued_runs(db_session)) > 3 and len(companies) == 31
    newest = [run for run in await queued_runs(db_session) if run.id not in {first_run.id for first_run in first}][0]
    sent = await batches.build(db_session, newest, NOW + timedelta(minutes=1))
    assert sent["skip_phone_lookup"] is True and all(account["skip_phone_lookup"] for account in sent["accounts"])
    # The panel shows the same figure.
    view = await service.overview(db_session, await rakesh(db_session))
    assert view.estimate.moltsets_tokens_left == 4
    # After a top-up, a run that reports more clears it.
    await end_with(db_session, FakeStudio(), first[1], {"accounts": [{"company_id": company, "contacts": [], "usage": {"moltsets_tokens_left": 500}} for company in first[1].request["company_ids"]], "usage": {"moltsets_tokens_left": 500}}, when=NOW + timedelta(minutes=5))
    await db_session.commit()
    assert await guards.tokens_left(db_session) == 500
    # A total and an account that disagree: the lowest counts, and a figure of nought isn't taken for nothing.
    await end_with(db_session, FakeStudio(), first[2], {"accounts": [{"company_id": company, "contacts": [], "usage": {"moltsets_tokens_left": 0}} for company in first[2].request["company_ids"][:1]], "usage": {"moltsets_tokens_left": 300}}, when=NOW + timedelta(minutes=6))
    await db_session.commit()
    assert await guards.tokens_left(db_session) == 0


async def test_a_blank_token_figure_says_nothing_and_doesnt_pause_the_job(db_session):
    await start(db_session)
    for number in range(31):
        await rep_account(db_session, f"Blank {number}")
    await db_session.commit()
    await tick(db_session)
    first = await queued_runs(db_session)
    await end_with(db_session, FakeStudio(), first[0], {"accounts": [{"company_id": company, "contacts": [], "usage": {"moltsets_tokens_left": 935}} for company in first[0].request["company_ids"]], "usage": {"moltsets_records": 10}})
    # A later run whose accounts and total both carry the key with nothing in it.
    await end_with(db_session, FakeStudio(), first[1], {"accounts": [{"company_id": company, "contacts": [], "usage": {"moltsets_tokens_left": None}} for company in first[1].request["company_ids"]], "usage": {"moltsets_tokens_left": None}}, when=NOW + timedelta(minutes=6))
    await db_session.commit()
    assert await guards.tokens_left(db_session) == 935
    await tick(db_session, NOW + timedelta(minutes=7))
    assert (await job(db_session, "M7")).status == "running"


@pytest.mark.parametrize(("usage", "counts", "says"), [
    ({"moltsets_records": 500}, {"account_usage": {"a": {"moltsets_records": 401}}}, "401 MoltSets records on account a"),
    ({"exa_searches": 30}, {"account_usage": {"a": {"exa_searches": 9}}}, "9 Exa searches on account a"),
    ({"fullenrich_credits": 900}, {"account_usage": {"a": {"fullenrich_credits": 301}}}, "301 FullEnrich credits on account a"),
    ({"fullenrich_credits": 301}, {}, "FullEnrich credits on 1 accounts, over the line of 300 each"),
    ({"moltsets_records": 401}, {}, "over the line of 400 each"),
    ({"heyreach_actions": 1}, {}, "HeyReach"),
    ({"moltsets_phone_tokens": 5}, {"directors_sent": 2, "created": 1}, "5 phone tokens"),
])  # fmt: skip
def test_what_counts_as_abnormal(usage, counts, says):
    run = StudioRunRecord(id=uuid.uuid4(), usage=usage, counts=counts, request={"company_ids": ["a"]})
    assert says in guards.abnormal(run, guards.DEFAULT_BUDGETS)


@pytest.mark.parametrize("request_body", [{"watch_ids": [str(number) for number in range(25)]}, {"agency": [{"domain": f"{number}.com"} for number in range(25)]}])
def test_an_intent_batch_counts_every_account_it_checked(request_body):
    fine = StudioRunRecord(id=uuid.uuid4(), usage={"exa_searches": 69}, counts={}, request=request_body)
    assert guards.abnormal(fine, guards.DEFAULT_BUDGETS) is None
    too_many = StudioRunRecord(id=uuid.uuid4(), usage={"exa_searches": 201}, counts={}, request=request_body)
    assert "201 Exa searches on 25 accounts" in guards.abnormal(too_many, guards.DEFAULT_BUDGETS)


def test_ordinary_use_isnt_abnormal():
    run = StudioRunRecord(id=uuid.uuid4(), usage={"moltsets_records": 3000, "exa_searches": 50, "moltsets_phone_tokens": 3, "heyreach_actions": 0, "fullenrich_credits": 1200}, counts={"directors_sent": 2, "created": 4}, request={"company_ids": [str(number) for number in range(10)]})
    assert guards.abnormal(run, guards.DEFAULT_BUDGETS) is None


async def test_abnormal_use_stops_the_job_and_emails_rakesh_and_dk(db_session):
    admin = await start(db_session)
    companies = [(await rep_account(db_session, f"Stop {number}"))[0] for number in range(35)]
    await db_session.commit()
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {"accounts": [{"company_id": str(company), "contacts": []} for company in companies], "usage": {"heyreach_actions": 2}})
    await tick(db_session, NOW + timedelta(minutes=3))
    state = await job(db_session, "M7")
    assert state.status == "stopped" and "HeyReach" in state.stop_reason
    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "migration.stopped"))).all()
    assert {person for send in sends for person in send.recipients} == {"rakesh@beacon.li", "dk@beacon.li"} and all("HeyReach" in send.body for send in sends)
    before = len(await queued_runs(db_session))
    await tick(db_session, NOW + timedelta(minutes=5))
    assert len(await queued_runs(db_session)) == before  # Nothing new, until Rakesh restarts it.
    await service.resume(db_session, admin, "M7", NOW)
    await tick(db_session, NOW + timedelta(minutes=6))
    assert len(await queued_runs(db_session)) > before


async def test_three_failed_batches_in_a_row_stop_it_and_a_good_one_resets_the_count(db_session):
    await start(db_session)
    companies = [(await rep_account(db_session, f"Fail {number}"))[0] for number in range(55)]
    await db_session.commit()
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    first = await queued_runs(db_session)
    await end_with(db_session, studio, first[0], {}, status="failed", error="Boom")
    await end_with(db_session, studio, first[1], {}, status="failed", error="Boom")
    wanted = [item["company_id"] for item in first[2].request["accounts"]]
    await end_with(db_session, studio, first[2], {"accounts": [{"company_id": company, "contacts": []} for company in wanted], "usage": {}}, when=NOW + timedelta(seconds=30))
    await tick(db_session, NOW + timedelta(minutes=3))
    state = await job(db_session, "M7")
    assert state.status == "running" and state.cursor["failed_in_a_row"] == 0 and companies
    await runs.tick(db_session, studio, NOW + timedelta(minutes=4))
    for run in [run for run in await queued_runs(db_session) if run.status == "running"]:
        await end_with(db_session, studio, run, {}, status="failed", error="Boom again")
    await tick(db_session, NOW + timedelta(minutes=5))
    state = await job(db_session, "M7")
    assert state.status == "stopped" and "3 batches failed in a row" in state.stop_reason and "Boom again" in state.stop_reason


async def test_a_run_counts_once_however_many_ticks_see_it(db_session):
    await start(db_session)
    company, _ = await rep_account(db_session, "Once Co")
    await db_session.commit()
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {"accounts": [{"company_id": str(company), "contacts": []}], "usage": {"exa_searches": 4}})
    await tick(db_session, NOW + timedelta(minutes=3))
    await tick(db_session, NOW + timedelta(minutes=5))
    assert (await job(db_session, "M7")).credits == {"exa_searches": 4}


# M6


async def _agency_scene(session) -> dict[str, uuid.UUID]:
    owner = await make_user(session, role="agency", name="Agency")
    scene = {"owner": owner}
    for name in ("hot", "signal", "quiet", "silent"):
        scene[name] = await make_account(session, name=f"{name.title()} Agency", domain=f"{name}-agency.com", assigned_to_id=owner)
    await session.commit()
    return scene


def event(domain: str, **fields: Any) -> dict[str, Any]:
    return {"event": "intent.updated", "domain": domain, "intent_score": 2, "trend": "flat", "checked_at": "2026-11-01", **fields}


async def test_agency_triage_and_silent_mode_tells_nobody(db_session):
    await start(db_session)
    scene = await _agency_scene(db_session)
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    sent = json.loads(next(item for _, item in studio.started if json.loads(item["data"]).get("mode") == "baseline")["data"])
    assert sent["mode"] == "baseline" and sent["silent"] is True
    assert {item["domain"] for item in sent["items"]} == {"hot-agency.com", "signal-agency.com", "quiet-agency.com", "silent-agency.com"}
    run = (await queued_runs(db_session, "M6"))[0]
    await end_with(db_session, studio, run, {"events": [
        event("hot-agency.com", intent_level="high", intent_score=9, new_signals=[{"type": "new_vp", "detail": "New VP"}]),
        {"event": "intent.high_trigger", "domain": "signal-agency.com", "idempotency_key": "s1", "intent_score": 8, "alert": {"title": "Budget", "kind": "buying_signal", "why_now": "RFP out"}},
        event("quiet-agency.com", intent_level="low"),
    ]})  # fmt: skip
    await tick(db_session, NOW + timedelta(minutes=3))

    hot = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "hot-agency.com"))
    assert (hot.status, hot.company_id) == ("agency_review", scene["hot"]) and hot.research["key_signals"]
    signal = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "signal-agency.com"))
    assert signal.status == "agency_review" and signal.research["reason"] == "RFP out"
    quiet = await db_session.get(AccountRecord, scene["quiet"], populate_existing=True)
    assert quiet.priority_tag == "agency_2026" and quiet.assigned_to_id == scene["owner"]
    assert (await db_session.get(AccountRecord, scene["silent"], populate_existing=True)).priority_tag is None  # No result, so nothing's decided.
    counts = (await job(db_session, "M6")).counts
    assert (counts["agency_to_annie"], counts["agency_tagged"], counts["agency_no_result"]) == (2, 1, 1)
    alert = await db_session.scalar(select(IntentAlertRecord).where(IntentAlertRecord.domain == "signal-agency.com"))
    assert alert.silent is True
    assert (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "intent.high_trigger"))).all() == []


async def test_baselines_are_capped_and_agency_goes_first(db_session, monkeypatch):
    monkeypatch.setattr(studio_jobs, "BASELINE_CAP", 3)
    await start(db_session)
    await _agency_scene(db_session)
    for number in range(6):
        await db_session.execute(text("INSERT INTO intent_watch (id, domain, company_name, segment, sweep_state, created_at, updated_at) VALUES (:id, :domain, :name, 'hot', '{}', :at, :at)"), {"id": uuid.uuid4(), "domain": f"hot{number}.com", "name": f"Hot {number}", "at": NOW})
    await db_session.commit()
    await tick(db_session)
    first = await queued_runs(db_session, "M6")
    assert sum(1 for run in first if run.request.get("agency")) == 1 and first[0].request.get("agency")
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    for run in first:
        await end_with(db_session, studio, run, {"events": []})
    await tick(db_session, NOW + timedelta(minutes=3))
    later = [run for run in await queued_runs(db_session, "M6") if not run.request.get("agency")]
    assert sum(len(run.request["watch_ids"]) for run in later) == 3


# Annie's actions


async def _review_row(session) -> SourcingAccountRecord:
    owner = await make_user(session, role="agency", name="Agency")
    company = await make_account(session, name="Review Co", domain="review-co.com", assigned_to_id=owner)
    row = SourcingAccountRecord(id=uuid.uuid4(), section="sales", motion="M1", domain="review-co.com", company_name="Review Co", company_id=company, status="agency_review", research={}, research_history=[], routing_notes=[], review_loop_state="none", created_at=NOW, updated_at=NOW)
    session.add(row)
    await session.commit()
    return row


async def test_approve_sends_an_agency_account_to_the_backlog_and_assigning_takes_agency_off_it(db_session):
    admin = await start(db_session)
    row = await _review_row(db_session)
    company = await db_session.get(AccountRecord, row.company_id)
    agency_user = company.assigned_to_id
    company.sdr_id = agency_user
    contact = await make_prospect(db_session, company.id, assigned_to_id=agency_user, sdr_id=agency_user)
    row.intent = 2  # What company research wrote over the intent check.
    await db_session.execute(text("INSERT INTO intent_score_history (id, domain, score, trend, checked_at, created_at) VALUES (:id, :domain, 6, 'up', '2026-11-01', :at)"), {"id": uuid.uuid4(), "domain": row.domain, "at": NOW})
    await db_session.commit()
    outcome = await review.approve(db_session, admin.user_id, {"sales"}, [row.id], NOW)
    assert outcome.changed == 1 and row.status == "approved" and row.backlog_at == NOW and row.intent == 6
    assert (await db_session.get(AccountRecord, company.id, populate_existing=True)).assigned_to_id == agency_user  # Only the backlog gives it an owner.
    with pytest.raises(NotFound):
        await agency.ignore(db_session, admin, row.id, NOW)

    ae = await make_user(db_session, role="ae", name="Ada AE", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    await db_session.commit()
    row_id = row.id
    await backlog.assign(db_session, admin, {"sales"}, [row_id], ae, NOW)
    # With an AE and no SDR yet the account stays in Unassigned (Annie, 5 Nov), and its AE is written all the same.
    assert row.status == "approved" and row.assigned_ae_id == ae
    assert await sync_assignments(db_session) == 1
    company = await db_session.get(AccountRecord, company.id, populate_existing=True)
    assert (company.assigned_to_id, company.sdr_id) == (ae, None)
    person = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert (person.assigned_to_id, person.sdr_id) == (ae, None)
    sdr = await make_user(db_session, role="sdr", name="Sam SDR", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    await backlog.assign_sdr(db_session, {"sales"}, [row_id], sdr, NOW)
    assert (await db_session.get(SourcingAccountRecord, row_id, populate_existing=True)).status == "assigned"  # both set: it leaves Unassigned


async def test_a_later_intent_check_leaves_an_approved_agency_account_where_it_is(db_session):
    admin = await start(db_session)
    row = await _review_row(db_session)
    await review.approve(db_session, admin.user_id, {"sales"}, [row.id], NOW)
    company = await db_session.get(AccountRecord, row.company_id)
    batch = await studio_jobs._batch_of(db_session, await db_session.get(MigrationJobRecord, "M6"), "Agency triage", NOW)
    await agency.to_annie(db_session, batch, company, row.domain, {"intent_level": "high", "intent_score": 8}, NOW)
    assert row.status == "approved"


async def test_ignore_and_revisit(db_session):
    admin = await start(db_session, go=False)
    row = await _review_row(db_session)
    await agency.ignore(db_session, admin, row.id, NOW)
    assert (row.status, row.ignore_reason) == ("ignored", "agency_low_fit")

    row.status = "agency_review"
    await db_session.commit()
    with pytest.raises(Unprocessable, match="future"):
        await agency.revisit(db_session, admin, row.id, date(2026, 1, 1), NOW)
    annie = await make_user(db_session, role="admin", name="Annie", email="annie@beacon.li")
    await db_session.commit()
    await agency.revisit(db_session, admin, row.id, date(2026, 12, 1), NOW)
    assert row.review_after == date(2026, 12, 1) and row.status == "ignored"
    assert (await db_session.get(AccountRecord, row.company_id, populate_existing=True)).priority_tag == "agency_2026"
    task = (await db_session.execute(text("SELECT title, assigned_to_id, due_at FROM tasks WHERE system_key = :key"), {"key": f"migration:revisit:{row.id}"})).one()
    assert task.title == "Revisit Review Co" and task.assigned_to_id == annie and task.due_at == datetime(2026, 12, 1)


# M8


async def _lookup_run(session, *companies: uuid.UUID) -> tuple[FakeStudio, StudioRunRecord]:
    slot = await session.get(StudioJobSlotRecord, "sourcing.rework")
    slot.studio_id, slot.enabled = "agent-qualifier", True
    await wire_agents(session)
    await session.commit()
    await tick(session)
    studio = FakeStudio()
    await runs.tick(session, studio, NOW)
    return studio, (await queued_runs(session, "M8"))[0]


async def _answer(session, run: StudioRunRecord, answer: list[dict[str, Any]] | str, when: datetime = NOW) -> None:
    """As Studio posts an agent's answer: its words inside agent_response, with the run's ID in the metadata."""
    words = answer if isinstance(answer, str) else json.dumps(answer, indent=2)
    await results.receive(session, {"metadata": {"crm_run_id": str(run.id), "job": "sourcing.rework"}, "agent_response": {"files": [], "result": words, "sessionId": "s1"}}, when)


async def test_a_look_up_goes_to_the_re_research_agent_as_its_domain_mode_with_hints(db_session):
    await start(db_session)
    lost = await make_account(db_session, name="Ramco Aviation", domain="ramco-aviation.unknown", headquarters="Chennai", region="India")
    await make_account(db_session, name="Ramco Systems", domain="ramco.com")
    await make_account(db_session, name="Unrelated Co", domain="unrelated.com")
    await make_prospect(db_session, lost, first_name="Ana", last_name="One", email="ana@ramco.com")
    await make_prospect(db_session, lost, first_name="Bob", last_name="Two", email="bob@gmail.com")
    await make_prospect(db_session, lost, first_name="Eve", last_name="Three", email="eve@beacon.li")
    studio, run = await _lookup_run(db_session, lost)
    assert run.job_slot == "sourcing.rework"
    target, sent = next(item for item in studio.started if item[1].get("mode") == "DOMAIN")
    assert sent["data"].startswith("DOMAIN: [")
    assert studio.agent_calls[-1]["metadata"]["crm_run_id"] == str(run.id)
    item = next(account for account in sent["accounts"] if account["company_id"] == str(lost))
    assert item["name"] == "Ramco Aviation"
    assert item["hints"]["contact_emails_domains"] == ["ramco.com"] and item["hints"]["country"] == "India"
    assert item["hints"]["related_accounts"] == [{"name": "Ramco Systems", "domain": "ramco.com"}]


async def test_a_look_up_sends_ten_companies_at_a_time(db_session):
    await start(db_session)
    for number in range(12):
        await make_account(db_session, name=f"Lost {number:02d}", domain=f"lost{number}.unknown")
    await _lookup_run(db_session)
    sizes = sorted(len(run.request["accounts"]) for run in await queued_runs(db_session, "M8"))
    assert sizes == [2, 10]


async def test_a_domain_is_written_only_when_its_sure_and_undo_takes_it_back(db_session):
    admin = await start(db_session)
    sure = await make_account(db_session, name="Sure Co", domain="sure.unknown")
    unsure = await make_account(db_session, name="Unsure Co", domain="unsure.unknown")
    taken = await make_account(db_session, name="Taken Co", domain="taken.unknown")
    twin = await make_account(db_session, name="Finquery Formerly", domain="twin.unknown")
    child = await make_account(db_session, name="Ramco Aviation", domain="child.unknown")
    await make_account(db_session, name="Holder", domain="holder.com")
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, [
        {"company_id": str(sure), "name": "Sure Co", "domain": "sure-real.com", "confidence": "high", "parent_name": None, "duplicate_of": None, "evidence_url": "https://sure-real.com/about", "usage": {"exa_searches": 2}},
        {"company_id": str(unsure), "name": "Unsure Co", "domain": "unsure-real.com", "confidence": "medium", "evidence_url": "https://unsure-real.com", "note": "Two companies share this name.", "usage": {"exa_searches": 2}},
        {"company_id": str(taken), "name": "Taken Co", "domain": "holder.com", "confidence": "high", "usage": {"exa_searches": 1}},
        {"company_id": str(twin), "name": "Finquery Formerly", "domain": "finquery.com", "confidence": "high", "duplicate_of": "FinQuery", "evidence_url": "https://finquery.com"},
        {"company_id": str(child), "name": "Ramco Aviation", "domain": "ramco.com", "confidence": "high", "parent_name": "Ramco Systems", "evidence_url": "https://ramco.com"},
    ])  # fmt: skip
    assert run.status == "succeeded" and run.usage == {"exa_searches": 5}
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await db_session.get(AccountRecord, sure, populate_existing=True)).domain == "sure-real.com"
    for company, placeholder in ((unsure, "unsure.unknown"), (taken, "taken.unknown"), (twin, "twin.unknown"), (child, "child.unknown")):
        assert (await db_session.get(AccountRecord, company, populate_existing=True)).domain == placeholder
    state = await job(db_session, "M8")
    assert (state.counts["domains_written"], state.counts["waiting_for_annie"], state.status) == (1, 4, "done")
    assert state.credits.get("exa_searches") == 5
    assert {item["domain"]: item["reason"] for item in state.report["waiting"]} == {
        "unsure-real.com": "Confidence is medium", "holder.com": "Another company already has that domain", "finquery.com": "It may be a duplicate of FinQuery", "ramco.com": "Its parent may be Ramco Systems",
    }  # fmt: skip
    view = await service.overview(db_session, admin)
    shown = next(item for item in view.waiting_domains if item.domain == "unsure-real.com")
    assert shown.evidence_url == "https://unsure-real.com" and shown.note == "Two companies share this name."
    # A look-up brings no research, so nothing lands on Account Research.
    assert await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "sure-real.com")) is None

    # Annie says the unsure one's right.
    await service.accept_domain(db_session, admin, unsure, NOW)
    assert (await db_session.get(AccountRecord, unsure, populate_existing=True)).domain == "unsure-real.com"

    for batch in (await db_session.execute(text("SELECT id FROM migration_batch WHERE job_key = 'M8'"))).scalars().all():
        await service.undo_batch(db_session, admin, batch, NOW)
    assert (await db_session.get(AccountRecord, sure, populate_existing=True)).domain == "sure.unknown"
    assert (await db_session.get(AccountRecord, unsure, populate_existing=True)).domain == "unsure.unknown"


async def test_a_written_domain_runs_eligibility_again_and_none_written_doesnt(db_session):
    await start(db_session)
    sure = await make_account(db_session, name="Sure Co", domain="sure.unknown")
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, [{"company_id": str(sure), "domain": "", "confidence": "low"}, {"company_id": str(uuid.uuid4()), "domain": "stranger.com", "confidence": "high"}])
    before = (await job(db_session, "M5")).status
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await job(db_session, "M8")).counts["not_found"] == 1
    assert before == "done" and (await job(db_session, "M5")).status == "done"
    # Nobody asked about that stranger.
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'stranger.com'")) == 0


async def test_a_domain_a_deleted_company_holds_waits_for_annie_and_the_tick_carries_on(db_session):
    await start(db_session)
    sure = await make_account(db_session, name="Sure Co", domain="sure.unknown")
    held = await make_account(db_session, name="Held HCM", domain="held.unknown")
    gone = await make_account(db_session, name="Held", domain="held-real.com")
    await db_session.execute(text("UPDATE companies SET deleted_at = :at WHERE id = :id"), {"at": NOW, "id": gone})
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, [{"company_id": str(held), "name": "Held HCM", "domain": "held-real.com", "confidence": "high"}, {"company_id": str(sure), "name": "Sure Co", "domain": "sure-real.com", "confidence": "high"}])
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await db_session.get(AccountRecord, held, populate_existing=True)).domain == "held.unknown"
    assert (await db_session.get(AccountRecord, sure, populate_existing=True)).domain == "sure-real.com"
    state = await job(db_session, "M8")
    assert (state.counts["domains_written"], state.counts["waiting_for_annie"]) == (1, 1)
    assert state.report["waiting"][0]["reason"] == "A deleted company still has that domain"


async def test_a_domain_that_breaks_the_unique_index_anyway_waits_for_a_person(db_session, monkeypatch):
    await start(db_session)
    held = await make_account(db_session, name="Held HCM", domain="held.unknown")
    await make_account(db_session, name="Other", domain="other-real.com")
    # Someone took it between the check and the write.
    monkeypatch.setattr(unknown_domains, "_TAKEN", text("SELECT false AS deleted WHERE false AND CAST(:domain AS text) IS NULL AND CAST(:id AS uuid) IS NULL"))
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, [{"company_id": str(held), "name": "Held HCM", "domain": "other-real.com", "confidence": "high"}])
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await db_session.get(AccountRecord, held, populate_existing=True)).domain == "held.unknown"
    assert (await job(db_session, "M8")).report["waiting"][0]["reason"] == "Another company already has that domain"


async def test_one_company_comes_back_the_same_as_many(db_session):
    await start(db_session)
    sure = await make_account(db_session, name="Sure Co", domain="sure.unknown")
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, "Here you go:\n" + json.dumps([{"company_id": str(sure), "domain": "sure-real.com", "confidence": "high"}]))
    assert run.status == "succeeded"
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await db_session.get(AccountRecord, sure, populate_existing=True)).domain == "sure-real.com"
    assert (await job(db_session, "M5")).status in ("not_started", "running", "done")


async def test_a_look_up_that_fails_doesnt_touch_a_reviewers_row(db_session):
    await start(db_session)
    await make_account(db_session, name="Lost Co", domain="lost.unknown")
    _, run = await _lookup_run(db_session)
    await results.receive(db_session, {"metadata": {"crm_run_id": str(run.id)}, "agent_response": {"result": "Something went wrong please try again later"}}, NOW)
    assert run.status == "failed"
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await job(db_session, "M8")).counts["runs_failed"] == 1


async def test_a_domain_nobody_found_stays_a_placeholder(db_session):
    await start(db_session)
    company = await make_account(db_session, name="Lost Co", domain="lost.unknown")
    _, run = await _lookup_run(db_session)
    await _answer(db_session, run, [{"company_id": str(company), "name": "Lost Co", "domain": None, "confidence": "low"}, {"company_id": "other", "domain": None}])
    await tick(db_session, NOW + timedelta(minutes=3))
    assert (await job(db_session, "M8")).counts["not_found"] == 1
    assert (await db_session.get(AccountRecord, company, populate_existing=True)).domain == "lost.unknown"


async def test_the_settings_row_exists_for_budgets(db_session):
    assert await db_session.get(MigrationSettingsRecord, 1) is not None
