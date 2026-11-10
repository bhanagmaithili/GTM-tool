"""Spec 31.17: hold accounts by owner, run Part 1, import the late sheets, release the rest, and nothing's looked up twice."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from gtm.integrations.google_workspace import DriveEntry, GoogleWorkspace
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.migration import done_means, estimates, service
from gtm.modules.migration.schemas import ExistingFolder, StartRun
from gtm.modules.sourcing import runs
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound
from tests.gtm.deal_cycle_helpers import FakeTokens
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio
from tests.gtm.test_gtm_migration_existing import XLSX, Folder, read_and_import, tick as folder_tick
from tests.gtm.test_gtm_migration_jobs import workbook
from tests.gtm.test_gtm_migration_studio import NOW, end_with, old_token_counts_still_count, job, person_out, plan_of, queued_runs, slots_wired, start, tick  # noqa: F401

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



async def _ready_to_start(session) -> Actor:
    """The snapshot's confirmed and the folder's in, and nobody's clicked anything."""
    admin = await start(session, go=False)
    folder = await job(session, "M2b")
    folder.status, folder.started_at, folder.finished_at = "done", NOW - timedelta(days=2), NOW - timedelta(days=2)
    await session.commit()
    return admin


async def _people(session) -> dict[str, uuid.UUID]:
    return {
        "bhavya": await make_user(session, role="ae", name="Bhavya Mukkera", email=f"{uuid.uuid4().hex[:6]}@beacon.li"),
        "dyuthith": await make_user(session, role="sdr", name="Dyuthith Din", email=f"{uuid.uuid4().hex[:6]}@beacon.li"),
        "sam": await make_user(session, role="sdr", name="Sam Rivera", email=f"{uuid.uuid4().hex[:6]}@beacon.li"),
    }


async def _scene(session, people: dict[str, uuid.UUID]) -> dict[str, uuid.UUID]:
    """One account for each way someone can own one, and two with nothing to do with them."""
    scene = {
        "their_ae": await make_account(session, name="Their AE", domain="their-ae.com", assigned_to_id=people["bhavya"]),
        "their_sdr": await make_account(session, name="Their SDR", domain="their-sdr.com", sdr_id=people["dyuthith"]),
        "deal_ae": await make_account(session, name="Deal AE", domain="deal-ae.com", sdr_id=people["sam"]),
        "deal_sdr": await make_account(session, name="Deal SDR", domain="deal-sdr.com", sdr_id=people["sam"]),
        "complete": await make_account(session, name="Complete Co", domain="complete-co.com", assigned_to_id=people["bhavya"]),
        "free": await make_account(session, name="Free Co", domain="free-co.com", sdr_id=people["sam"]),
        "old_deal": await make_account(session, name="Old Deal", domain="old-deal.com", sdr_id=people["sam"]),
    }
    await make_deal(session, scene["deal_ae"], name="Theirs", stage="demo_done", assigned_to_id=people["bhavya"])
    await make_deal(session, scene["deal_sdr"], name="Theirs too", stage="qualified_lead", sdr_id=people["dyuthith"])
    # Someone on a lost deal doesn't own what's open now.
    await make_deal(session, scene["old_deal"], name="Lost", stage="closed_lost", assigned_to_id=people["bhavya"])
    await make_deal(session, scene["old_deal"], name="Current", stage="demo_scheduled", assigned_to_id=people["sam"])
    for number, title in enumerate(("VP Services", "Director Delivery", "Implementation Manager")):
        await make_prospect(session, scene["complete"], first_name=f"Full{number}", title=title, email=f"full{number}@complete-co.com", phone="+1 555", linkedin_url=f"https://linkedin.com/in/full{number}-complete", prospect_status="ready")
    await session.commit()
    return scene


HELD = ("their_ae", "their_sdr", "deal_ae", "deal_sdr", "complete")


async def _start_with_holds(session, admin: Actor, people: dict[str, uuid.UUID]) -> None:
    await tick(session)
    await service.start_run(session, admin, "prospecting", NOW, StartRun(held_user_ids=[people["bhavya"], people["dyuthith"]]))


def _sent_to_studio(studio: FakeStudio) -> set[str]:
    return {item["company_name"] for _, started in studio.started for item in json.loads(started["data"]).get("accounts", [])}


async def test_starting_with_a_hold_runs_only_part_1_and_nothing_is_spent_on_a_held_account(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await _start_with_holds(db_session, admin, people)
    for name in HELD:
        assert (await plan_of(db_session, scene[name])).status == "held", name
    assert (await plan_of(db_session, scene["free"])).status == "planned" and (await plan_of(db_session, scene["old_deal"])).status == "planned"

    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    assert _sent_to_studio(studio) == {"Free Co", "Old Deal"}
    assert (await plan_of(db_session, scene["free"])).status != "held"
    for name in HELD:
        assert (await plan_of(db_session, scene[name])).status == "held", name

    # Part 1 finishes. The job isn't done, because the held accounts aren't, and it says so.
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {
        "accounts": [{"company_id": str(scene[name]), "contacts": [person_out(name.title().replace("_", ""))], "usage": {"moltsets_records": 5, "exa_searches": 1}} for name in ("free", "old_deal")],
        "usage": {"moltsets_records": 10, "exa_searches": 2},
    })  # fmt: skip
    await tick(db_session)
    m7 = await job(db_session, "M7")
    assert m7.status == "running" and m7.counts["part_1_done"] is True and m7.stop_reason == "Part 1 is done. 5 accounts are held - waiting for rep data."
    used = run.counts["account_usage"] if run.counts else {}
    assert not {str(scene[name]) for name in HELD} & set(used)

    view = await service.overview(db_session, admin)
    assert view.release_held is not None and view.release_held.can_click and {item.status for item in view.held_accounts} == {"held - waiting for rep data"}
    assert {item.company for item in view.held_accounts} == {"Their AE", "Their SDR", "Deal AE", "Deal SDR", "Complete Co"}
    assert {person.name for person in view.held_users} == {"Bhavya Mukkera", "Dyuthith Din"}
    assert next(check for check in view.done_means if check.key == "prospecting").ok


async def test_release_is_rakeshs_it_waits_for_the_import_and_it_only_runs_whats_held(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await _start_with_holds(db_session, admin, people)
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {"accounts": [{"company_id": str(scene[name]), "contacts": [person_out(name.title().replace("_", ""))]} for name in ("free", "old_deal")]})
    await tick(db_session)

    annie = Actor(user_id=admin.user_id, email="annie@beacon.li", name="Annie", role="admin")
    with pytest.raises(Forbidden, match="Rakesh"):
        await service.release_held(db_session, annie, NOW)
    assert not (await service.overview(db_session, annie)).release_held.can_click

    # Dedupe to eligibility are catching up with a late sheet: it waits, or it'd pay for what the sheet has.
    planning = await job(db_session, "M5")
    finished, planning.status = planning.finished_at, "not_started"
    await db_session.commit()
    with pytest.raises(Conflict, match="running again"):
        await service.release_held(db_session, admin, NOW)
    assert not (await service.overview(db_session, admin)).release_held.can_click
    planning.status, planning.finished_at = "done", finished
    await db_session.commit()

    view = await service.release_held(db_session, admin, NOW)
    assert view.release_held is None and view.held_accounts == []
    assert (await plan_of(db_session, scene["their_ae"])).status == "planned" and (await plan_of(db_session, scene["complete"])).status == "skipped"
    await tick(db_session)
    second = FakeStudio()
    await runs.tick(db_session, second, NOW)
    assert _sent_to_studio(second) == {"Their AE", "Their SDR", "Deal AE", "Deal SDR"}
    with pytest.raises(Conflict, match="No accounts are held"):
        await service.release_held(db_session, admin, NOW)

    latest = [item for item in await queued_runs(db_session) if item.id != run.id][0]
    await end_with(db_session, second, latest, {"accounts": [{"company_id": str(scene[name]), "contacts": [person_out(name.title().replace("_", ""))]} for name in HELD if name != "complete"]})
    await tick(db_session)
    assert (await job(db_session, "M7")).status == "done"


async def test_a_new_pass_keeps_what_is_held_held_and_never_runs_anything_twice(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await _start_with_holds(db_session, admin, people)
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    run = (await queued_runs(db_session))[0]
    await end_with(db_session, studio, run, {"accounts": [{"company_id": str(scene["free"]), "contacts": [person_out("Freda")]}, {"company_id": str(scene["old_deal"]), "error": "Nope"}]})
    await tick(db_session)
    assert (await plan_of(db_session, scene["free"])).status == "done" and (await plan_of(db_session, scene["old_deal"])).status == "failed"

    # Their sheet came in: a contact on a held account, and eligibility runs again.
    await make_prospect(db_session, scene["their_ae"], first_name="Sheet", title="VP Services", email="sheet@their-ae.com", prospect_status="ready")
    planning = await job(db_session, "M5")
    planning.status, planning.finished_at = "not_started", None
    await db_session.commit()
    await tick(db_session)
    held = await plan_of(db_session, scene["their_ae"])
    assert (held.status, held.mode) == ("held", "fill")
    assert (await plan_of(db_session, scene["free"])).status == "done" and (await plan_of(db_session, scene["old_deal"])).status == "failed"
    third = FakeStudio()
    await runs.tick(db_session, third, NOW)
    assert third.started == []

    # Once they're released, a later pass doesn't hold them again.
    await service.release_held(db_session, admin, NOW)
    planning = await job(db_session, "M5")
    planning.status, planning.finished_at = "not_started", None
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, scene["their_sdr"])).status in ("planned", "queued")


async def test_a_person_who_isnt_there_cant_be_held(db_session):
    admin = await _ready_to_start(db_session)
    await tick(db_session)
    with pytest.raises(NotFound):
        await service.start_run(db_session, admin, "prospecting", NOW, StartRun(held_user_ids=[uuid.uuid4()]))


async def test_starting_with_nobody_held_runs_everything(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await tick(db_session)
    view = await service.start_run(db_session, admin, "prospecting", NOW)
    assert view.release_held is None and view.estimate.held.accounts == 0 and (await plan_of(db_session, scene["their_ae"])).status == "planned"


async def test_the_estimate_shows_both_parts_side_by_side_while_rakesh_chooses(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    await _scene(db_session, people)
    await make_account(db_session, name="Nobody Co", domain="nobody-co.com")
    await db_session.commit()
    await tick(db_session)
    view = await service.overview(db_session, admin)
    assert {person.name for person in view.hold_choices} >= {"Bhavya Mukkera", "Dyuthith Din", "Sam Rivera"}
    assert view.estimate.part_1.accounts == 7 and view.estimate.held.accounts == 0 and view.release_held is None
    assert view.estimate.left_out["skip_unassigned"] >= 1

    chosen = await service.estimate_with(db_session, admin, [people["bhavya"], people["dyuthith"]])
    assert chosen.part_1.accounts == 2 and chosen.held.accounts == 5 and chosen.held.skip == 1 and chosen.held.new == 4
    assert chosen.held.moltsets_records == 4 * 400 and chosen.held.exa_searches == 4 * 6 and chosen.part_1.moltsets_records == 2 * 400
    assert chosen.tokens_warning is None and chosen.export_31_oct["part_1"]["accounts"] == 312 and chosen.export_31_oct["older_review"]["accounts"] == 255
    # Nothing changed, and only Start does that.
    assert (await service.overview(db_session, admin)).estimate.held.accounts == 0

    # Fewer tokens left than this could use is a warning, and the guard's still what stops it.
    await db_session.execute(
        text("INSERT INTO studio_run_log (id, job_slot, status, is_test, queued_at, ended_at, usage, counts, skipped) VALUES (:id, 'prospecting', 'succeeded', false, :at, :at, CAST(:usage AS jsonb), '{}', '[]')"),
        {"id": uuid.uuid4(), "at": NOW, "usage": json.dumps({"moltsets_tokens_left": 11})},
    )
    warned = await service.estimate_with(db_session, admin, [people["bhavya"]])
    assert warned.moltsets_tokens_left == 11 and "11 are left" in warned.tokens_warning and "10-token guard" in warned.tokens_warning


def test_a_fill_or_new_could_cost_a_search_and_an_enrichment_only_what_is_missing():
    budgets = {"moltsets_records_per_account_stop": 400, "exa_per_account": 6}
    assert estimates.expected("enrich", {"contacts": 4, "missing_emails": 1, "missing_mobiles": 2, "missing_linkedin": 3}, None, budgets) == (6, 2, 0, 21)
    assert estimates.expected("fill", {"contacts": 2, "missing_mobiles": 1}, None, budgets) == (400, 7, 6, 76)
    assert estimates.expected("new", {"contacts": 0}, 5000, budgets) == (400, 12, 6, 132)
    assert estimates.expected("skip", {}, None, budgets) == (0, 0, 0, 0)


async def test_intent_isnt_held(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    db_session.add(IntentWatchRecord(id=uuid.uuid4(), domain="their-ae.com", company_name="Their AE", company_id=scene["their_ae"], segment="hot", sweep_state={}, created_at=NOW, updated_at=NOW))
    await db_session.commit()
    await _start_with_holds(db_session, admin, people)
    await service.start_run(db_session, admin, "intent", NOW)
    await tick(db_session)
    studio = FakeStudio()
    await runs.tick(db_session, studio, NOW)
    sent = [json.loads(item["data"]) for _, item in studio.started if json.loads(item["data"]).get("mode") == "baseline"]
    assert "their-ae.com" in {watch["domain"] for payload in sent for watch in payload["items"]}
    assert (await plan_of(db_session, scene["their_ae"])).status == "held"


async def test_done_means_notices_a_held_or_out_of_scope_account_that_went(db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await _start_with_holds(db_session, admin, people)
    await db_session.execute(
        text("INSERT INTO studio_run_log (id, job_slot, status, is_test, queued_at, counts, skipped, request) VALUES (:id, 'prospecting', 'queued', false, :at, '{}', '[]', CAST(:request AS jsonb))"),
        {"id": uuid.uuid4(), "at": NOW, "request": json.dumps({"migration_job": "M7", "company_ids": [str(scene["their_ae"])]})},
    )
    check = next(item for item in await done_means.checks(db_session) if item.key == "prospecting")
    assert not check.ok and "1 held" in check.detail
    await db_session.execute(text("DELETE FROM studio_run_log WHERE request->>'migration_job' = 'M7'"))

    # A deal that's reached POC on an account prospecting ran for.
    plan = await plan_of(db_session, scene["free"])
    plan.status = "done"
    await make_deal(db_session, scene["free"], name="Now at POC", stage="poc_wip")
    check = next(item for item in await done_means.checks(db_session) if item.key == "prospecting")
    assert not check.ok and "1 out of scope" in check.detail


async def test_a_held_account_says_so_in_the_account_list(api, db_session):
    admin = await _ready_to_start(db_session)
    people = await _people(db_session)
    scene = await _scene(db_session, people)
    await _start_with_holds(db_session, admin, people)
    token = token_for(admin.user_id, "admin")
    response = await api.get("/api/v2/accounts", params={"limit": 50}, headers=bearer(token))
    assert response.status_code == 200
    held = {item["id"]: item["held_for_rep_data"] for item in response.json()["items"]}
    assert held[str(scene["their_ae"])] is True and held[str(scene["free"])] is False


# Reading the folder again.


class ChangingFolder(Folder):
    """A folder whose files have the time they last changed, as Drive's do."""

    def __init__(self, files: dict[str, tuple[str, str, Any]]) -> None:
        super().__init__(files)
        self.modified = dict.fromkeys(files, "2026-10-31T10:00:00Z")

    async def list_folder(self, user_id, folder_id):
        return [DriveEntry(id=file_id, name=name, mime=mime, path=name, modified=self.modified.get(file_id)) for file_id, (name, mime, _) in self.files.items()]


HEADERS = ["Company", "Domain", "Name", "Email"]


def _sheet(company: str, domain: str, first: str) -> bytes:
    return workbook({"Contacts": [HEADERS, [company, domain, f"{first} Lee", f"{first.lower()}@{domain}"]]})


async def _contacts(session) -> int:
    return await session.scalar(text("SELECT count(*) FROM contacts"))


async def test_reading_the_folder_again_only_offers_what_is_new_or_changed(db_session):
    admin = await start(db_session, go=False)
    google = ChangingFolder({"f1": ("First.xlsx", XLSX, _sheet("First Co", "first-read.com", "Ada"))})
    state = await read_and_import(db_session, admin, google)
    assert state.status == "done" and state.cursor["imported"]["f1"]["modified"] == "2026-10-31T10:00:00Z"
    assert (await job(db_session, "M5")).status == "done"
    first_finished = state.finished_at

    # A late sheet joins: only it's offered, the first stays known, and M3 to M5 run again.
    google.files["f2"] = ("Late.xlsx", XLSX, _sheet("Late Co", "late-read.com", "Bo"))
    google.modified["f2"] = "2026-11-01T10:00:00Z"
    state = await read_and_import(db_session, admin, google)
    assert state.status == "done"
    assert set(state.cursor["imported"]) == {"f1", "f2"} and state.finished_at >= first_finished
    files = {item["id"]: item for item in state.report["files"]}
    assert files["f1"]["already_imported"] is True and files["f1"]["tabs"] == [] and files["f2"]["tabs"]
    assert (await job(db_session, "M5")).status == "done"
    assert await db_session.scalar(text("SELECT count(*) FROM contacts WHERE email = 'bo@late-read.com'")) == 1

    # Someone edits the first one, and it's offered again.
    google.modified["f1"] = "2026-11-01T11:00:00Z"
    await service.read_existing_folder(db_session, admin, ExistingFolder(link="https://drive.google.com/drive/folders/folder123"), NOW)
    await folder_tick(db_session, google)
    state = await job(db_session, "M2b")
    files = {item["id"]: item for item in state.report["files"]}
    assert state.status == "dry_run_done" and files["f1"]["tabs"] and files["f2"].get("already_imported") is True


async def test_with_nothing_new_it_stays_done_and_eligibility_needn_t_run_again(db_session):
    admin = await start(db_session, go=False)
    google = ChangingFolder({"f1": ("First.xlsx", XLSX, _sheet("First Co", "still-read.com", "Ada"))})
    state = await read_and_import(db_session, admin, google)
    finished, planned = state.finished_at, (await job(db_session, "M5")).finished_at
    before = await _contacts(db_session)
    await service.read_existing_folder(db_session, admin, ExistingFolder(link="https://drive.google.com/drive/folders/folder123"), NOW + timedelta(hours=1))
    assert next(item for item in (await service.overview(db_session, admin)).starts if item.key == "prospecting").why_not is not None
    await folder_tick(db_session, google, NOW + timedelta(hours=1))
    state = await job(db_session, "M2b")
    assert state.status == "done" and state.report["nothing_new"] is True and state.finished_at == finished
    assert (await job(db_session, "M5")).finished_at == planned and await _contacts(db_session) == before
    assert next(item for item in (await service.overview(db_session, admin)).starts if item.key == "prospecting").why_not is None


async def test_undoing_a_file_makes_it_new_again(db_session):
    admin = await start(db_session, go=False)
    rep = await make_user(db_session, role="sdr", name="Sam Rivera", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    google = ChangingFolder({"f1": ("First.xlsx", XLSX, _sheet("First Co", "undo-read.com", "Ada")), "f2": ("Sam Rivera.xlsx", XLSX, _sheet("Sam Co", "sam-read.com", "Bo"))})
    state = await read_and_import(db_session, admin, google, reps={"f2": rep})
    imported = state.cursor["imported"]
    assert set(imported) == {"f1", "f2"} and imported["f1"]["batch"] != imported["f2"]["batch"]

    # A rep's file has its own batch: undoing it only forgets that file.
    await service.undo_batch(db_session, admin, uuid.UUID(imported["f2"]["batch"]), NOW)
    state = await job(db_session, "M2b")
    assert set(state.cursor["imported"]) == {"f1"}

    await service.undo_batch(db_session, admin, uuid.UUID(imported["f1"]["batch"]), NOW)
    state = await job(db_session, "M2b")
    assert state.cursor["imported"] == {} and state.status == "stopped"


async def test_the_client_says_when_a_file_changed_with_a_shortcuts_from_the_file_it_points_at():
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("fields", "").startswith("modifiedTime"):
            assert request.url.path.endswith("/target")
            return httpx.Response(200, json={"modifiedTime": "2026-11-01T00:00:00Z", "owners": [{"emailAddress": "mahesh@beacon.li"}]})
        return httpx.Response(200, json={"files": [
            {"id": "a", "name": "A.xlsx", "mimeType": XLSX, "modifiedTime": "2026-10-30T00:00:00Z", "owners": [{"emailAddress": "rakesh@beacon.li"}]},
            {"id": "s", "name": "Mahesh", "mimeType": "application/vnd.google-apps.shortcut", "modifiedTime": "2026-01-01T00:00:00Z", "shortcutDetails": {"targetId": "target", "targetMimeType": XLSX}},
        ]})  # fmt: skip

    found = await GoogleWorkspace(FakeTokens(), transport=httpx.MockTransport(answer)).list_folder(uuid.uuid4(), "root")
    assert [(entry.id, entry.modified, entry.owner) for entry in found] == [("a", "2026-10-30T00:00:00Z", "rakesh@beacon.li"), ("target", "2026-11-01T00:00:00Z", "mahesh@beacon.li")]
