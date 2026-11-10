"""Spec 31.16: M2b imports the existing-data folder, prospecting waits for it, and there are three start buttons and an estimate."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text

from gtm.integrations.google_workspace import DriveEntry, GoogleError, GoogleWorkspace, Sheet, Tab, file_id_of
from gtm.modules.deals.models import DealRecord
from gtm.modules.migration import estimates, existing_import, monday_drafts, runner, service, sheet_import, sheet_service, sheets
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord, MigrationJobRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.schemas import ExistingFileChoice, ExistingFolder, ExistingImport, MigrationSettingsChange, SnapshotConfirm
from gtm.modules.prospect_runs import batches
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace, row
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_migration_jobs import FakeInstantly, job, sessions_of, workbook

NOW = datetime(2026, 11, 1, 22, 0)


@pytest.fixture(autouse=True)
async def old_token_counts_still_count(db_session):
    """These tests run on a clock of their own, so a count reported "then" is not too old to go by (the real rule: gtm/modules/enrichment/providers.phone_tokens)."""
    from gtm.modules.enrichment.models import EnrichmentSettingsRecord

    db_session.add(EnrichmentSettingsRecord(id=1, provider_order={}, blocked={}, alert_emails=[], tokens_stale_hours=1_000_000))
    await db_session.flush()
FOLDER = "https://drive.google.com/drive/folders/folder123"
HEADERS = ["First name", "Last name", "Title", "Company", "Domain", "Email", "Email status", "Mobile", "LinkedIn", "Deal name", "Stage", "Amount", "Close date", "Next step", "Owner", "Industry", "Employees", "HQ", "Favourite colour"]


class Folder(FakeWorkspace):
    def __init__(self, files: dict[str, tuple[str, str, Any]]) -> None:
        super().__init__()
        self.files = files
        self.listing_fails = False

    async def list_folder(self, user_id, folder_id):
        if self.listing_fails:
            raise GoogleError("Google refused listing a folder (404).", status=404)
        return [DriveEntry(id=file_id, name=name, mime=mime, path=f"Sub/{name}") for file_id, (name, mime, _) in self.files.items()]

    async def download(self, user_id, file_id):
        content = self.files[file_id][2]
        if isinstance(content, Exception):
            raise content
        return content

    async def read_sheet(self, user_id, file_id):
        return self.files[file_id][2]


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def folder_of(rows: list[list[Any]], *, name: str = "Deals.xlsx", headers: list[str] = HEADERS) -> Folder:
    return Folder({"f1": (name, XLSX, workbook({"Active": [headers, *rows]}))})


async def tick(session, google, when: datetime = NOW, source: Any = None) -> dict[str, Any]:
    return await runner.tick(sessions_of(session), source if source is not None else FakeInstantly(), when, google=google)


async def rakesh(session) -> Actor:
    user = await make_user(session, role="admin", name="Rakesh V", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="rakesh@beacon.li", name="Rakesh V", role="admin")


async def confirmed(session) -> Actor:
    admin = await rakesh(session)
    await service.confirm_snapshot(session, admin, SnapshotConfirm(note="Backup"), NOW - timedelta(days=1))
    # These scenes are a handful of contacts, so any merge is a big share of them.
    await service.change_settings(session, admin, MigrationSettingsChange(merge_stop_percent=100), NOW)
    return admin


async def read_and_import(session, admin, google, *, reps: dict[str, Any] | None = None) -> MigrationJobRecord:
    await service.read_existing_folder(session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(session, google)
    state = await job(session, "M2b")
    files = {}
    for item in state.report["files"]:
        tabs = [tab for tab in item["tabs"] if not tab.get("read_me")]
        if tabs:
            files[item["id"]] = ExistingFileChoice(rep_id=(reps or {}).get(item["id"]), tabs={tab["name"]: {column["header"]: column["field"] for column in tab["columns"]} for tab in tabs}, roles={tab["name"]: tab["role"] for tab in tabs})
    await service.import_existing_folder(session, admin, ExistingImport(files=files, listing=(await job(session, "M2b")).report.get("listing")), NOW)
    await tick(session, google)
    return await job(session, "M2b")


async def contact_by(session, email: str) -> ProspectRecord | None:
    return await session.scalar(select(ProspectRecord).where(ProspectRecord.email == email).execution_options(populate_existing=True))


def button(view, key: str):
    return next(item for item in view.starts if item.key == key)


# The folder.


def test_a_drive_folder_link_gives_its_id():
    assert file_id_of(FOLDER) == "folder123" and file_id_of("https://drive.google.com/drive/u/0/folders/abc?usp=sharing") == "abc"


def test_columns_are_recognised_with_deals_for_the_folder_and_as_before_for_a_rep_sheet():
    found = sheets.detect(HEADERS, existing=True)
    assert found["Deal name"] == "deal_name" and found["Stage"] == "deal_stage" and found["Amount"] == "deal_amount" and found["Close date"] == "deal_close_date" and found["Owner"] == "owner" and found["Industry"] == "company_industry" and found["Employees"] == "company_employees" and found["HQ"] == "company_hq"
    assert found["Email"] == "email" and found["Email status"] == "email_status" and found["Favourite colour"] is None
    assert sheets.detect(["Stage", "Email status", "Email"])["Stage"] == "status"
    assert sheets.detect(["Email status", "Email"]) == {"Email status": "email_status", "Email": "email"}


@pytest.mark.parametrize(("stated", "status", "grade"), [("", None, "B"), ("Valid", "valid", "A"), ("verified", "valid", "A"), ("Invalid", "bounced", "F"), ("Hard bounce", "bounced", "F"), ("catch-all", "unknown", "C"), ("B", None, "B"), ("A", None, "A"), ("who knows", None, "B")])
def test_a_stated_email_status_is_kept(stated, status, grade):
    assert sheets.email_verdict(stated) == (status, grade)


async def test_reading_the_client_walks_subfolders_and_pages():
    pages = {
        ("root", None): {"files": [{"id": "a", "name": "A.xlsx", "mimeType": XLSX}, {"id": "sub", "name": "Sub", "mimeType": "application/vnd.google-apps.folder"}], "nextPageToken": "p2"},
        ("root", "p2"): {"files": [
            {"id": "b", "name": "B", "mimeType": "application/vnd.google-apps.spreadsheet"},
            {"id": "s1", "name": "Mahesh Prospects", "mimeType": "application/vnd.google-apps.shortcut", "shortcutDetails": {"targetId": "target", "targetMimeType": "application/vnd.google-apps.spreadsheet"}},
            {"id": "s2", "name": "Same again", "mimeType": "application/vnd.google-apps.shortcut", "shortcutDetails": {"targetId": "a", "targetMimeType": XLSX}},
            {"id": "s3", "name": "Linked folder", "mimeType": "application/vnd.google-apps.shortcut", "shortcutDetails": {"targetId": "linked", "targetMimeType": "application/vnd.google-apps.folder"}},
        ]},
        ("sub", None): {"files": [{"id": "c", "name": "C.csv", "mimeType": "text/csv"}]},
        ("linked", None): {"files": [{"id": "d", "name": "D.csv", "mimeType": "text/csv"}]},
    }
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=b"bytes")
        if request.url.params.get("fields", "").startswith("modifiedTime"):
            return httpx.Response(200, json={"modifiedTime": "2026-11-01T00:00:00Z", "owners": [{"emailAddress": "mahesh@beacon.li"}]})
        folder = request.url.params["q"].split("'")[1]
        return httpx.Response(200, json=pages[(folder, request.url.params.get("pageToken"))])

    client = GoogleWorkspace(FakeTokens(), transport=httpx.MockTransport(answer))
    found = await client.list_folder(uuid.uuid4(), "root")
    assert [(entry.id, entry.path) for entry in found] == [("a", "A.xlsx"), ("b", "B"), ("target", "Mahesh Prospects"), ("c", "Sub/C.csv"), ("d", "Linked folder/D.csv")]
    assert found[2].mime == "application/vnd.google-apps.spreadsheet"
    assert await client.download(uuid.uuid4(), "a") == b"bytes"


async def test_a_folder_needs_the_snapshot_and_a_real_link(db_session):
    admin = await rakesh(db_session)
    with pytest.raises(Conflict, match="snapshot"):
        await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Backup"), NOW)
    with pytest.raises(Unprocessable):
        await service.read_existing_folder(db_session, admin, ExistingFolder(link="https://example.com/not a link"), NOW)


async def test_the_worker_lists_every_file_with_its_tabs_rows_and_columns_and_writes_nothing(db_session):
    admin = await confirmed(db_session)
    await make_user(db_session, role="sdr", name="Sam Rivera", email="sam-existing@beacon.li")
    before = await db_session.scalar(text("SELECT count(*) FROM contacts"))
    grid = Sheet(title="Prospects", tabs=[Tab(title="All", rows=[row("Name", "Email"), row("Ada Lee", "ada@acme.com")])])
    google = Folder({
        "f1": ("Deals.xlsx", XLSX, workbook({"Active": [HEADERS, ["Ada", "Lee"]], "Blank": []})),
        "f2": ("Prospects", existing_import.SHEET_MIME, grid),
        "f3": ("Sam Rivera leads.csv", "text/csv", b"First name,Last name\nBo,Ng\n"),
        "f4": ("Notes.pdf", "application/pdf", b""),
        "f5": ("Broken.xlsx", XLSX, GoogleError("Google refused reading a file (403).", status=403)),
    })  # fmt: skip
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    assert (await service.overview(db_session, admin)).existing_folder_link == FOLDER
    await tick(db_session, google)
    state = await job(db_session, "M2b")
    files = {item["id"]: item for item in state.report["files"]}
    assert state.status == "dry_run_done" and state.report["file_count"] == 3 and state.report["row_count"] == 3
    assert [tab["name"] for tab in files["f1"]["tabs"]] == ["Active"] and files["f1"]["name"] == "Sub/Deals.xlsx" and files["f1"]["rep_id"] is None
    assert files["f2"]["tabs"][0]["columns"][1]["example"] == "ada@acme.com"
    assert files["f3"]["rep_id"] is not None
    assert "left out" in files["f4"]["error"] and "wouldn't open" in files["f5"]["error"]
    assert await db_session.scalar(text("SELECT count(*) FROM contacts")) == before


async def test_a_folder_google_wont_open_stops_and_says_why_and_resume_tries_again(db_session):
    admin = await confirmed(db_session)
    google = folder_of([])
    google.listing_fails = True
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, google)
    state = await job(db_session, "M2b")
    assert state.status == "stopped" and "wouldn't open that folder" in state.stop_reason
    google.listing_fails = False
    await service.resume(db_session, admin, "M2b", NOW)
    await tick(db_session, google)
    assert (await job(db_session, "M2b")).status == "dry_run_done"


async def test_a_server_with_no_google_says_so(db_session):
    admin = await confirmed(db_session)
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, None)
    assert "no Google access" in (await job(db_session, "M2b")).stop_reason


# The rows.


async def test_rows_become_companies_contacts_and_deals_with_their_source(db_session):
    admin = await confirmed(db_session)
    ae = await make_user(db_session, role="ae", name="Pat Doe", email="pat-existing@beacon.li")
    rows = [
        ["Dana", "Lee", "VP Services", "New Co", "newco-existing.com", "dana@newco-existing.com", "Valid", "+1 336 555 0100", "https://linkedin.com/in/dana-existing", "New Co pilot", "Demo Done", "$40,000", "2026-12-15", "Send the ROI", "pat-existing@beacon.li", "Payroll", "1,200", "Paris, France", "Blue"],
        ["Bo", "Ng", "Analyst", "New Co", "newco-existing.com", "bo@newco-existing.com", "", "", "", "", "", "", "", "", "", "", "", "", ""],
    ]
    state = await read_and_import(db_session, admin, folder_of(rows))
    assert state.status == "done" and state.counts["companies_created"] == 1 and state.counts["created"] == 2 and state.counts["deals_created"] == 1 and state.counts["deals_linked"] == 1
    dana = await contact_by(db_session, "dana@newco-existing.com")
    assert dana.source == "existing_import" and dana.source_detail == "Sub/Deals.xlsx/Active" and dana.email_status == "valid" and dana.email_grade == "A" and dana.phone == "+13365550100" and dana.phone_source == "existing_import" and dana.phone_type == "mobile"
    assert dana.enrichment_data["sheet_extra"]["Favourite colour"] == "Blue"
    bo = await contact_by(db_session, "bo@newco-existing.com")
    assert bo.email_grade == "B" and bo.company_id == dana.company_id
    company = (await db_session.execute(text("SELECT name, domain, assigned_to_id, industry, employee_count, headquarters, migration_batch_id FROM companies WHERE id = :id"), {"id": dana.company_id})).first()
    assert company.name == "New Co" and company.domain == "newco-existing.com" and company.assigned_to_id == ae and company.industry == "Payroll" and company.employee_count == 1200 and company.headquarters == "Paris, France" and company.migration_batch_id is not None
    deal = await db_session.scalar(select(DealRecord).where(DealRecord.company_id == dana.company_id))
    assert deal.name == "New Co pilot" and deal.stage == "demo_done" and str(deal.value) == "40000.00" and deal.close_date_est.isoformat() == "2026-12-15" and deal.next_step == "Send the ROI" and deal.source == "existing_import" and deal.assigned_to_id == ae
    assert (await db_session.execute(text("SELECT count(*) FROM deal_stage_history WHERE deal_id = :id AND to_stage = 'demo_done'"), {"id": deal.id})).scalar() == 1


async def test_what_is_already_here_only_has_its_blanks_filled_and_a_deal_keeps_its_stage(db_session):
    admin = await confirmed(db_session)
    company = await make_account(db_session, name="Old Co", domain="oldco-existing.com")
    deal_id = await make_deal(db_session, company, name="Old Co - Beacon", stage="qualified_lead")
    person = await make_prospect(db_session, company, first_name="Dana", last_name="Lee", title="CFO", email="dana@oldco-existing.com", phone=None)
    rows = [["Dana", "Lee", "COO", "Old Co", "oldco-existing.com", "dana@oldco-existing.com", "", "+1 336 555 0111", "", "", "Demo Done", "5000", "", "Call back", "", "Payroll", "", "", ""]]
    state = await read_and_import(db_session, admin, folder_of(rows))
    assert state.counts["created"] == 0 and state.counts["matched"] == 1 and state.counts["conflicts"] == 1 and state.counts["deal_stage_differs"] == 1 and state.counts["deals_created"] == 0 and state.counts["deals_filled"] == 1 and state.counts["companies_created"] == 0
    found = await db_session.get(ProspectRecord, person, populate_existing=True)
    assert found.title == "CFO" and found.phone == "+13365550111" and found.phone_source == "existing_import" and found.enrichment_data["migration_conflicts"][0]["value"] == "COO"
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    assert deal.stage == "qualified_lead" and str(deal.value) == "5000.00" and deal.next_step == "Call back"


async def test_rows_it_cant_place_wait_and_a_status_isnt_mistaken_for_a_stage(db_session):
    admin = await confirmed(db_session)
    rows = [
        ["Ada", "Lee", "", "Nameless Co", "", "ada@gmail.com", "", "", "", "", "", "", "", "", "", "", "", "", ""],
        ["Cy", "Tan", "", "Stage Co", "stageco-existing.com", "cy@stageco-existing.com", "", "", "", "Stage Co pilot", "Somewhere new", "", "", "", "", "", "", "", ""],
        ["Di", "Fox", "", "Note Co", "noteco-existing.com", "di@noteco-existing.com", "", "", "", "", "Contacted twice", "", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "kept"],
    ]
    state = await read_and_import(db_session, admin, folder_of(rows))
    assert state.status == "done" and state.counts["deals_held"] == 1 and state.counts["deals_created"] == 0
    held = {row_.data["first_name"]: row_ for row_ in (await db_session.scalars(select(MigrationUnmatchedRowRecord))).all()}
    assert "No company in the CRM matches" in held["Ada"].reason and "isn't a stage" in held["Cy"].reason and "Di" not in held
    assert held["Cy"].file_name == "Sub/Deals.xlsx" and held["Cy"].tab == "Active"
    assert (await contact_by(db_session, "cy@stageco-existing.com")) is not None
    note = (await db_session.execute(text("SELECT content FROM activities a JOIN contacts c ON c.id = a.contact_id WHERE c.email = 'di@noteco-existing.com'"))).scalar()
    assert "Status: Contacted twice" in note and "Imported from Sub/Deals.xlsx/Active" in note
    assert await db_session.scalar(select(DealRecord).where(DealRecord.name == "Stage Co pilot")) is None


async def test_a_held_deal_row_goes_back_in_as_a_deal_once_placed(db_session):
    admin = await confirmed(db_session)
    rows = [["Ada", "Lee", "", "Nameless Co", "", "ada@gmail.com", "", "", "", "Nameless deal", "Demo Done", "", "", "", "", "", "", "", ""]]
    await read_and_import(db_session, admin, folder_of(rows))
    waiting = await db_session.scalar(select(MigrationUnmatchedRowRecord))
    company = await make_account(db_session, name="Nameless Company Ltd", domain="nameless-existing.com")
    await sheet_service.map_row(db_session, admin, waiting.id, company, NOW)
    person = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.company_id == company))
    assert person.source == "existing_import" and person.email is None and person.enrichment_data["sheet_extra"]["personal_email"] == "ada@gmail.com"
    deal = await db_session.scalar(select(DealRecord).where(DealRecord.company_id == company))
    assert deal.name == "Nameless deal" and deal.stage == "demo_done"


async def test_importing_the_same_folder_twice_changes_nothing_more(db_session):
    admin = await confirmed(db_session)
    rows = [["Dana", "Lee", "VP", "New Co", "twice-existing.com", "dana@twice-existing.com", "", "", "", "Pilot", "Demo Done", "100", "", "", "", "", "", "", ""]]
    await read_and_import(db_session, admin, folder_of(rows))
    counts = lambda: db_session.execute(text("SELECT (SELECT count(*) FROM contacts), (SELECT count(*) FROM companies), (SELECT count(*) FROM deals), (SELECT count(*) FROM activities), (SELECT count(*) FROM deal_contacts)"))  # noqa: E731
    before = (await counts()).first()
    # Drive didn't say when it changed, so it's offered again, and importing it again is harmless.
    state = await read_and_import(db_session, admin, folder_of(rows))
    assert state.status == "done" and tuple((await counts()).first()) == tuple(before)


async def test_a_rep_sheet_in_the_folder_goes_in_as_that_reps_sheet(db_session):
    admin = await confirmed(db_session)
    await make_account(db_session, name="Rep Co", domain="repco-existing.com")
    rep = await make_user(db_session, role="sdr", name="Sam Rivera", email="sam-rep@beacon.li")
    google = folder_of([["Ada", "Lee", "", "Rep Co", "repco-existing.com", "ada@repco-existing.com", "", "", "", "", "", "", "", "", "", "", "", "", ""], ["Bo", "Ng", "", "Missing Co", "missing-existing.com", "bo@missing-existing.com", "", "", "", "", "", "", "", "", "", "", "", "", ""]], name="Sam Rivera.xlsx")
    state = await read_and_import(db_session, admin, google, reps={"f1": rep})
    ada = await contact_by(db_session, "ada@repco-existing.com")
    assert state.status == "done" and ada.source == "rep_sheet" and ada.source_detail == "Sam Rivera/Sub/Sam Rivera.xlsx"
    # A company on a rep's sheet that the CRM doesn't have comes in as theirs. One it has keeps its owner.
    bo = await contact_by(db_session, "bo@missing-existing.com")
    assert bo is not None and state.counts["companies_created"] == 1
    assert (await db_session.execute(text("SELECT sdr_id FROM companies WHERE id = :id"), {"id": bo.company_id})).scalar() == rep
    assert (await db_session.execute(text("SELECT sdr_id, assigned_to_id FROM companies WHERE domain = 'repco-existing.com'"))).first() == (None, None)
    batch = await db_session.scalar(select(MigrationBatchRecord).where(MigrationBatchRecord.job_key == "M2", MigrationBatchRecord.rep_id == rep))
    assert batch is not None and (await job(db_session, "M2")).counts["created"] == 2
    assert next(item for item in (await service.overview(db_session, admin)).reps if item.id == rep).sheets == 1


async def test_a_deal_from_the_folder_is_an_older_deal_to_the_deal_cycle(db_session):
    from gtm.modules.dealcycle import meetings, stages
    from gtm.modules.dealcycle.models import DealStateRecord

    admin = await confirmed(db_session)
    rows = [[f"P{stage}", "Lee", "", f"{stage} Co", f"{stage.replace('_', '-')}-older-existing.com", f"p@{stage.replace('_', '-')}-older-existing.com", "", "", "", f"{stage} deal", stage, "", "", "", "", "", "", "", ""] for stage in ("demo_scheduled", "demo_done", "closed_lost")]
    await read_and_import(db_session, admin, folder_of(rows))
    deals = (await db_session.scalars(select(DealRecord).where(DealRecord.source == "existing_import"))).all()
    assert {deal.stage for deal in deals} == {"demo_scheduled", "demo_done", "closed_lost"}
    await db_session.execute(text("UPDATE studio_job_slots SET webhook_sealed = 'sealed', enabled = true WHERE key = 'deal_cycle'"))
    started = NOW - timedelta(days=5)
    assert await meetings.scan_moved_to_demo(db_session, started, NOW) == 0
    assert await stages.scan_held_by_hand(db_session, started, NOW) == 0
    assert await stages.scan_lost(db_session, started, NOW) == 0
    assert await db_session.scalar(select(DealStateRecord.qualified_status).where(DealStateRecord.deal_id.in_([deal.id for deal in deals]))) is None


async def test_rows_the_database_wont_take_stop_it_until_someone_has_looked(db_session, monkeypatch):
    from sqlalchemy.exc import DBAPIError

    from gtm.modules.migration import existing_rows

    admin = await confirmed(db_session)
    real = existing_rows.take_row

    async def fussy(sheet, book, row_, number, *, company=None):
        if row_.first_name == "Bad":
            raise DBAPIError("INSERT", {}, Exception("no"))
        return await real(sheet, book, row_, number, company=company)

    monkeypatch.setattr(existing_rows, "take_row", fussy)
    rows = [["Bad", "Row", "", "Bad Co", "bad-existing.com", "b@bad-existing.com"], ["Good", "Row", "", "Good Co", "good-existing.com", "g@good-existing.com"]]
    state = await read_and_import(db_session, admin, folder_of(rows))
    assert state.status == "stopped" and "1 rows wouldn't go in" in state.stop_reason and state.counts["rows_failed"] == 1 and await contact_by(db_session, "g@good-existing.com") is not None
    assert "existing data" in button(await service.overview(db_session, admin), "prospecting").why_not
    await service.resume(db_session, admin, "M2b", NOW)
    await tick(db_session, folder_of(rows))
    assert (await job(db_session, "M2b")).status == "done"


async def test_undoing_it_takes_it_all_back_and_locks_prospecting(db_session):
    admin = await confirmed(db_session)
    rows = [["Dana", "Lee", "VP", "Undo Co", "undo-existing.com", "dana@undo-existing.com", "", "", "", "Pilot", "Demo Done", "100", "", "", "", "", "", "", ""]]
    await read_and_import(db_session, admin, folder_of(rows))
    batch = await db_session.scalar(select(MigrationBatchRecord).where(MigrationBatchRecord.job_key == "M2b"))
    await service.undo_batch(db_session, admin, batch.id, NOW)
    assert await contact_by(db_session, "dana@undo-existing.com") is None
    assert (await db_session.execute(text("SELECT count(*) FROM companies WHERE domain = 'undo-existing.com'"))).scalar() == 0
    assert await db_session.scalar(select(DealRecord).where(DealRecord.name == "Pilot")) is None
    assert (await db_session.execute(text("SELECT count(*) FROM sourcing_batches WHERE filename = 'Existing data folder'"))).scalar() == 0
    state = await job(db_session, "M2b")
    assert state.status == "stopped" and "Resume" in state.stop_reason
    view = await service.overview(db_session, admin)
    assert "existing data" in button(view, "prospecting").why_not


async def test_a_file_that_wont_read_on_import_stops_it_and_resume_finishes_the_rest(db_session):
    admin = await confirmed(db_session)
    good = workbook({"Active": [HEADERS, ["Dana", "Lee", "", "Go Co", "go-existing.com", "dana@go-existing.com"]]})
    google = Folder({"f1": ("Good.xlsx", XLSX, good), "f2": ("Later.xlsx", XLSX, good)})
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, google)
    state = await job(db_session, "M2b")
    files = {item["id"]: ExistingFileChoice(tabs={tab["name"]: {column["header"]: column["field"] for column in tab["columns"]} for tab in item["tabs"]}) for item in state.report["files"]}
    await service.import_existing_folder(db_session, admin, ExistingImport(files=files, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)
    google.files["f2"] = ("Later.xlsx", XLSX, GoogleError("Google refused reading a file (403).", status=403))
    await tick(db_session, google)
    state = await job(db_session, "M2b")
    assert state.status == "stopped" and "Later.xlsx" in state.stop_reason and state.cursor["finished"] == ["f1"]
    assert "existing data" in button(await service.overview(db_session, admin), "prospecting").why_not
    google.files["f2"] = ("Later.xlsx", XLSX, good)
    await service.resume(db_session, admin, "M2b", NOW)
    await tick(db_session, google)
    assert (await job(db_session, "M2b")).status == "done"


async def test_only_a_checked_folder_can_be_imported_and_only_known_files_and_fields(db_session):
    admin = await confirmed(db_session)
    with pytest.raises(Conflict):
        await service.import_existing_folder(db_session, admin, ExistingImport(files={}, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)
    google = folder_of([["Dana", "Lee"]])
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, google)
    with pytest.raises(NotFound):
        await service.import_existing_folder(db_session, admin, ExistingImport(files={"nope": ExistingFileChoice(tabs={"Active": {}})}, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)
    with pytest.raises(Unprocessable):
        await service.import_existing_folder(db_session, admin, ExistingImport(files={"f1": ExistingFileChoice(tabs={"Active": {"Stage": "password"}})}, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)
    with pytest.raises(Unprocessable):
        await service.import_existing_folder(db_session, admin, ExistingImport(files={"f1": ExistingFileChoice(tabs={})}, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)


# The folder's own rules (handoff log, 2026-10-31).


@pytest.mark.parametrize(("raw", "number", "direct"), [
    ("1 336-555-0101", "+13365550101", False), ("44 7800 900123", "+447800900123", False), ("+1 (336) 555-0101", "+13365550101", False),
    ("d+1 336-555-0101", "+13365550101", True), ("D+44 20 7946 0958", "+442079460958", True), ("336-555-0101", "336-555-0101", False), ("+12", "+12", False), ("ask reception", "ask reception", False),
])  # fmt: skip
def test_phones_get_their_plus_and_direct_lines_are_told_apart(raw, number, direct):
    assert sheets.phone_number(raw) == (number, "direct" if direct else None)


def test_not_revealed_is_blank_and_personal_addresses_stay_out_of_the_email_field():
    headers = ["First name", "Email", "Prospeo Mobile"]
    mapping = sheets.detect(headers, existing=True)
    row = sheet_import.read_row(headers, ["Ada", "Ada@Gmail.com", "Not revealed"], mapping)
    assert row.email == "" and row.extra["personal_email"] == "ada@gmail.com" and row.mobile == ""
    row = sheet_import.read_row(headers, ["Ada", "ada@acme.com", "1 336-555-0101"], mapping)
    assert row.email == "ada@acme.com" and row.mobile == "1 336-555-0101" and row.phone_source == "prospeo"


async def test_phones_from_the_folder_are_stored_by_what_they_are(db_session):
    admin = await confirmed(db_session)
    headers = ["First name", "Last name", "Company", "Domain", "Email", "Work Direct Phone", "Mobile Phone"]
    rows = [["Ada", "Lee", "Phone Co", "phone-existing.com", "ada@phone-existing.com", "1 415-555-0102", "1 336-555-0101"]]
    await read_and_import(db_session, admin, folder_of(rows, headers=headers))
    ada = await contact_by(db_session, "ada@phone-existing.com")
    assert ada.phone == "+13365550101" and ada.phone_type == "mobile" and ada.additional_phones == [{"number": "+14155550102", "label": "direct"}]
    # A sheet that marks its direct lines means the rest are mobiles, as in Pravalika's.
    headers = ["Account", "Name", "Title", "Email", "Phone", "Phone 2", "LinkedIn", "Pravalika list", "Owner"]
    rows = [["Mark Co", "Bo Ng", "", "bo@mark-existing.com", "1 336-555-0103", "d+1 415-555-0104", "", "TSIA", ""], ["Mark Co", "Cy Tan", "", "cy@mark-existing.com", "d+1 415-555-0105", "", "", "TSIA", ""]]
    await read_and_import(db_session, admin, folder_of(rows, headers=headers))
    bo, cy = await contact_by(db_session, "bo@mark-existing.com"), await contact_by(db_session, "cy@mark-existing.com")
    assert bo.phone == "+13365550103" and bo.phone_type == "mobile" and bo.additional_phones == [{"number": "+14155550104", "label": "direct"}]
    assert cy.phone == "+14155550105" and cy.phone_type == "direct"
    assert bo.enrichment_data["sheet_extra"]["Pravalika list"] == "TSIA"


async def test_someone_with_an_email_at_another_company_waits_and_a_person_can_place_them(db_session):
    admin = await confirmed(db_session)
    blackline = await make_account(db_session, name="Blackline", domain="blackline-existing.com")
    headers = ["Account", "Name", "Email"]
    rows = [["Blackline", "Andrew Moved", "andrew@medallia-existing.com"], ["Blackline", "Steven Here", "steven@blackline-existing.com"], ["Agile One", "Vickie Elsewhere", "vickie@ain1-existing.com"]]
    state = await read_and_import(db_session, admin, folder_of(rows, headers=headers))
    assert state.counts["moved_flagged"] == 2 and await contact_by(db_session, "steven@blackline-existing.com") is not None and await contact_by(db_session, "andrew@medallia-existing.com") is None
    held = {row_.data["first_name"]: row_ for row_ in (await db_session.scalars(select(MigrationUnmatchedRowRecord))).all()}
    assert "may have moved" in held["Andrew"].reason and "may have moved" in held["Vickie"].reason
    await sheet_service.map_row(db_session, admin, held["Andrew"].id, blackline, NOW)
    assert (await contact_by(db_session, "andrew@medallia-existing.com")).company_id == blackline
    # Someone the CRM already has by that address isn't held. They're merged by the usual rules, and the difference is noted.
    other = await make_account(db_session, name="Other", domain="other-move-existing.com")
    known = await make_prospect(db_session, other, first_name="Kim", last_name="Doe", email="kim@other-move-existing.com")
    state = await read_and_import(db_session, admin, folder_of([["Blackline", "Kim Doe", "kim@other-move-existing.com"]], headers=headers))
    found = await db_session.get(ProspectRecord, known, populate_existing=True)
    assert found.company_id == other and found.enrichment_data["migration_conflicts"][0]["field"] == "company"


async def test_misspelt_company_names_match_by_their_email_domain(db_session):
    admin = await confirmed(db_session)
    company = await make_account(db_session, name="PowerSchool", domain="powerschool.com")
    headers = ["Company", "Name", "Email"]
    rows = [["Powershool", "Ada Lee", "ada@powerschool.com"], ["PowerSchool, Inc.", "Bo Ng", "bo@powerschool.com"]]
    state = await read_and_import(db_session, admin, folder_of(rows, headers=headers))
    assert state.counts["companies_created"] == 0 and (await contact_by(db_session, "ada@powerschool.com")).company_id == company and (await contact_by(db_session, "bo@powerschool.com")).company_id == company


async def test_a_merged_company_column_fills_down(db_session):
    admin = await confirmed(db_session)
    company = await make_account(db_session, name="Merged Co", domain="merged-existing.com")
    other = await make_account(db_session, name="Next Co", domain="next-existing.com")
    headers = ["Company", "Name", "Title"]
    rows = [["Merged Co", "Ada Lee", "CFO"], ["", "Bo Ng", "COO"], ["Next Co", "Cy Tan", "CEO"], ["", "Di Fox", "CTO"]]
    await read_and_import(db_session, admin, folder_of(rows, headers=headers))
    people = {row_.first_name: row_.company_id for row_ in (await db_session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([company, other])))).all()}
    assert people == {"Ada": company, "Bo": company, "Cy": other, "Di": other}


async def test_a_read_me_tab_is_for_reading_and_tabs_say_their_job_by_their_name(db_session):
    admin = await confirmed(db_session)
    book = workbook({"Read me": [["Phones", "d+ means a direct line"], ["Owner", "Every row is Pravalika's"]], "Need Prospecting - Phones": [["Name", "Company"]], "Dump - Only for Tracking": [["Name", "Company"]], "Contacts": [["Name", "Company"], ["Ada", "A"]]})
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, Folder({"f1": ("Sandeep.xlsx", XLSX, book)}))
    tabs = {tab["name"]: tab for tab in (await job(db_session, "M2b")).report["files"][0]["tabs"]}
    assert tabs["Read me"]["read_me"] is True and "Phones: d+ means a direct line" in tabs["Read me"]["notes"] and "Owner: Every row is Pravalika's" in tabs["Read me"]["notes"]
    assert tabs["Contacts"]["role"] == "import" and tabs["Contacts"].get("read_me") is None and tabs["Need Prospecting - Phones"]["role"] == "fill" and tabs["Dump - Only for Tracking"]["role"] == "tracking"


async def test_a_tab_marked_for_fill_only_looks_up_whats_missing_and_a_tracking_tab_prospects_nothing(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="ae", name="Sandeep K", email="sandeep-existing@beacon.li")
    filling = await make_account(db_session, name="Fill Co", domain="fill-existing.com", assigned_to_id=rep)
    complete = await make_account(db_session, name="Whole Co", domain="whole-existing.com", assigned_to_id=rep)
    headers = ["Company", "Name", "Email", "Mobile", "Domain", "LinkedIn"]
    book = workbook({
        "Need Prospecting - Phones": [headers, ["Fill Co", "Ada Lee", "", "", "fill-existing.com", ""], ["Whole Co", "Bo Ng", "bo@whole-existing.com", "+1 336 555 0106", "whole-existing.com", "https://linkedin.com/in/bo-ng-existing"]],
        "Dump - Only for Tracking": [headers, ["Track Co", "Cy Tan", "cy@track-existing.com", "", "track-existing.com", ""]],
    })  # fmt: skip
    google = Folder({"f1": ("Sandeep Prospect List", XLSX, book)})
    state = await read_and_import(db_session, admin, google, reps={"f1": rep})
    assert state.status == "done" and (await job(db_session, "M5")).status == "done"
    plan = await db_session.get(MigrationAccountPlanRecord, filling, populate_existing=True)
    # Only what they're missing, with no search. Her phone's a gap, though only a Director-and-above's gets looked up.
    assert plan.mode == "enrich" and plan.detail["missing_emails"] == 1 and plan.detail["missing_phones"] == 1 and plan.detail["missing_mobiles"] == 0
    assert (await db_session.get(MigrationAccountPlanRecord, complete, populate_existing=True)).mode == "skip"
    # The new company from the tracking tab has no owner, even on a rep's own sheet, so it isn't prospected.
    cy = await contact_by(db_session, "cy@track-existing.com")
    assert cy is not None and cy.enrichment_data["migration_role"] == "tracking"
    assert await db_session.get(MigrationAccountPlanRecord, cy.company_id, populate_existing=True) is None
    assert (await db_session.execute(text("SELECT assigned_to_id, sdr_id FROM companies WHERE id = :id"), {"id": cy.company_id})).first() == (None, None)


async def test_accounts_on_more_than_one_reps_sheet_are_listed_and_the_owner_stays(db_session):
    admin = await confirmed(db_session)
    owner = await make_user(db_session, role="ae", name="Owner Person", email="owner-existing@beacon.li")
    pravalika = await make_user(db_session, role="ae", name="Pravalika J", email="pravalika-existing@beacon.li")
    mahesh = await make_user(db_session, role="ae", name="Mahesh R", email="mahesh-existing@beacon.li")
    shared = await make_account(db_session, name="Vistex", domain="vistex-existing.com", assigned_to_id=owner)
    headers = ["Company", "Domain", "Name", "Email"]
    google = Folder({
        "f1": ("Pravalika J.xlsx", XLSX, workbook({"Contacts": [headers, ["Vistex", "vistex-existing.com", "Ada Lee", "ada@vistex-existing.com"], ["Only Hers", "hers-existing.com", "Bo Ng", "bo@hers-existing.com"]]})),
        "f2": ("Mahesh R.xlsx", XLSX, workbook({"Leads": [headers, ["Vistex", "vistex-existing.com", "Ada Lee", "ada@vistex-existing.com"], ["Vistex", "vistex-existing.com", "Cy Tan", "cy@vistex-existing.com"]]})),
    })  # fmt: skip
    state = await read_and_import(db_session, admin, google, reps={"f1": pravalika, "f2": mahesh})
    assert state.report["overlaps"] == [{"company": "Vistex", "owner": "Owner Person", "reps": ["Mahesh R", "Pravalika J"]}]
    assert (await db_session.execute(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": shared})).scalar() == owner
    assert await db_session.scalar(text("SELECT count(*) FROM contacts WHERE email = 'ada@vistex-existing.com'")) == 1


async def test_the_estimate_says_how_many_phone_tokens_are_left(db_session):
    await db_session.execute(text("INSERT INTO studio_run_log (id, job_slot, status, is_test, queued_at, ended_at, usage, counts, skipped) VALUES (:id, 'prospecting', 'succeeded', false, :at, :at, CAST(:usage AS jsonb), '{}', '[]')"), {"id": uuid.uuid4(), "at": NOW, "usage": '{"moltsets_tokens_left": 98}'})
    assert (await estimates.build(db_session, await service.settings_of(db_session))).moltsets_tokens_left == 98


# M3 to M5 go again, and prospecting waits.


async def test_dedupe_history_and_eligibility_run_again_over_what_came_in(db_session):
    admin = await confirmed(db_session)
    company = await make_account(db_session, name="Again Co", domain="again-existing.com", assigned_to_id=await make_user(db_session, role="ae", name="Pat", email="pat-again@beacon.li"))
    await tick(db_session, folder_of([]))
    first = (await job(db_session, "M5")).report["eligible"]
    assert (await job(db_session, "M3")).status == "done" and (await job(db_session, "M5")).status == "done" and first >= 1
    plan = await db_session.get(MigrationAccountPlanRecord, company, populate_existing=True)
    assert plan.mode == "new"
    # A deal at POC in the folder takes the account out of prospecting, and the plan follows.
    rows = [["Ada", "Lee", "", "Again Co", "again-existing.com", "ada@again-existing.com", "", "", "", "Again deal", "POC Agreed", "", "", "", "", "", "", "", ""]]
    await read_and_import(db_session, admin, folder_of(rows))
    for key in ("M3", "M4", "M5"):
        assert (await job(db_session, key)).status == "done", key
    assert await db_session.get(MigrationAccountPlanRecord, company, populate_existing=True) is None
    assert (await job(db_session, "M5")).report["left_out_by_reason"]["skip_late_stage"] >= 1


async def test_dedupe_waits_while_it_imports(db_session):
    admin = await confirmed(db_session)
    google = folder_of([["Dana", "Lee", "", "Wait Co", "wait-existing.com", "dana@wait-existing.com"]])
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(db_session, google)
    state = await job(db_session, "M2b")
    files = {item["id"]: ExistingFileChoice(tabs={tab["name"]: {column["header"]: column["field"] for column in tab["columns"]} for tab in item["tabs"]}) for item in state.report["files"]}
    await service.import_existing_folder(db_session, admin, ExistingImport(files=files, listing=(await job(db_session, "M2b")).report.get("listing")), NOW)
    assert existing_import.is_importing(await job(db_session, "M2b"))
    # With no time left in the tick, the import can't finish, and the jobs after it don't start on half of it.
    await runner.tick(sessions_of(db_session), FakeInstantly(), NOW, google=google, budget=-1)
    assert existing_import.is_importing(await job(db_session, "M2b")) and (await job(db_session, "M3")).status != "running"


# The three buttons.


async def test_three_buttons_for_rakesh_only_and_each_starts_only_its_own(db_session):
    admin = await rakesh(db_session)
    other = Actor(user_id=admin.user_id, email="annie@beacon.li", name="Annie", role="admin")
    view = await service.overview(db_session, admin)
    assert [(item.key, item.job) for item in view.starts] == [("intent", "M6"), ("resourcing", "M8"), ("prospecting", "M7")]
    assert all(not item.can_click and "snapshot" in item.why_not for item in view.starts)
    with pytest.raises(Conflict, match="snapshot"):
        await service.start_run(db_session, admin, "intent", NOW)
    await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Backup"), NOW)
    view = await service.overview(db_session, other)
    assert not button(view, "intent").can_click and "Only Rakesh" in button(view, "intent").why_not
    with pytest.raises(Forbidden, match="Rakesh"):
        await service.start_run(db_session, other, "intent", NOW)
    with pytest.raises(NotFound):
        await service.start_run(db_session, admin, "everything", NOW)
    view = await service.start_run(db_session, admin, "intent", NOW)
    assert button(view, "intent").started_at is not None and not button(view, "intent").can_click and button(view, "intent").why_not is None
    assert button(view, "resourcing").started_at is None and button(view, "resourcing").can_click and button(view, "resourcing").why_not is None and button(view, "prospecting").started_at is None
    view = await service.start_run(db_session, admin, "resourcing", NOW)
    assert button(view, "resourcing").started_at is not None and not button(view, "resourcing").can_click


async def test_prospecting_stays_locked_until_the_import_and_eligibility_have_finished_and_says_why(db_session):
    admin = await confirmed(db_session)
    await tick(db_session, folder_of([]))
    view = await service.overview(db_session, admin)
    assert (await job(db_session, "M5")).status == "done"
    assert not button(view, "prospecting").can_click and "Waiting for existing data" in button(view, "prospecting").why_not
    with pytest.raises(Conflict, match="existing data"):
        await service.start_run(db_session, admin, "prospecting", NOW)
    # Done, but eligibility is older than the import.
    imported = await job(db_session, "M2b")
    imported.status, imported.finished_at = "done", NOW + timedelta(hours=1)
    await db_session.flush()
    view = await service.overview(db_session, admin)
    assert "running again" in button(view, "prospecting").why_not
    with pytest.raises(Conflict, match="running again"):
        await service.start_run(db_session, admin, "prospecting", NOW)
    imported.finished_at = NOW - timedelta(days=2)
    await db_session.flush()
    view = await service.overview(db_session, admin)
    assert button(view, "prospecting").can_click and button(view, "prospecting").why_not is None
    view = await service.start_run(db_session, admin, "prospecting", NOW)
    assert button(view, "prospecting").started_at is not None


async def _eligible_account(session, *, name: str = "Queue Co"):
    rep = await make_user(session, role="ae", name=f"Rep {uuid.uuid4().hex[:4]}", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    return await make_account(session, name=name, domain=f"{uuid.uuid4().hex[:8]}.com", assigned_to_id=rep)


async def _prospecting_runs(session) -> list[StudioRunRecord]:
    rows = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting"))).all()
    return [row_ for row_ in rows if (row_.request or {}).get("migration_job") == "M7"]


async def _wire_prospecting(session) -> None:
    await session.execute(text("UPDATE studio_job_slots SET studio_id = coalesce(studio_id, key), enabled = true, webhook_sealed = 'sealed' WHERE key = 'prospecting'"))


async def test_replan_adds_an_account_that_has_its_domain_now_and_leaves_what_is_done(db_session):
    admin = await confirmed(db_session)
    finished = await _eligible_account(db_session, name="Finished Co")
    waiting = await _eligible_account(db_session, name="Waiting Co")
    await db_session.execute(text("UPDATE companies SET domain = 'waiting-co.unknown' WHERE id = :id"), {"id": waiting})
    await tick(db_session, folder_of([]))
    assert (await job(db_session, "M5")).status == "done"
    assert await db_session.get(MigrationAccountPlanRecord, waiting) is None
    done = await db_session.get(MigrationAccountPlanRecord, finished)
    done.status = "done"
    await db_session.execute(text("UPDATE companies SET domain = 'waiting-co.com' WHERE id = :id"), {"id": waiting})
    await db_session.flush()

    other = Actor(user_id=admin.user_id, email="annie@beacon.li", name="Annie", role="admin")
    with pytest.raises(Forbidden, match="Rakesh"):
        await service.replan(db_session, other, NOW)
    await service.replan(db_session, admin, NOW)
    assert (await job(db_session, "M5")).status == "not_started"
    with pytest.raises(Conflict, match="already running"):
        await service.replan(db_session, admin, NOW)
    await tick(db_session, folder_of([]))

    assert (await job(db_session, "M5")).status == "done"
    db_session.expire_all()
    assert (await db_session.get(MigrationAccountPlanRecord, waiting)).status == "planned"
    assert (await db_session.get(MigrationAccountPlanRecord, finished)).status == "done"


async def test_m7_only_queues_once_its_button_and_the_import_say_so_and_stops_if_the_import_is_undone(db_session):
    admin = await confirmed(db_session)
    await _eligible_account(db_session)
    await _wire_prospecting(db_session)
    await tick(db_session, folder_of([]))
    assert (await job(db_session, "M7")).status == "dry_run_done" and await _prospecting_runs(db_session) == []
    # The intent button doesn't start it.
    await service.start_run(db_session, admin, "intent", NOW)
    await tick(db_session, folder_of([]))
    assert (await job(db_session, "M7")).status == "dry_run_done" and await _prospecting_runs(db_session) == []
    imported = await job(db_session, "M2b")
    imported.status, imported.finished_at = "done", NOW - timedelta(days=2)
    await db_session.flush()
    await service.start_run(db_session, admin, "prospecting", NOW)
    await tick(db_session, folder_of([]))
    assert (await job(db_session, "M7")).status == "running" and len(await _prospecting_runs(db_session)) == 1
    # A second account turns up, and the import's been taken back: nothing new goes.
    imported = await job(db_session, "M2b")
    imported.status = "stopped"
    await db_session.flush()
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded' WHERE job_slot = 'prospecting'"))
    await db_session.execute(text("UPDATE migration_account_plan SET status = 'planned', run_id = NULL"))
    await tick(db_session, folder_of([]))
    state = await job(db_session, "M7")
    assert "existing data" in (state.stop_reason or "") and len([run for run in await _prospecting_runs(db_session) if run.status == "queued"]) == 0


async def test_each_account_in_a_prospecting_run_lists_who_it_already_has(db_session):
    await rakesh(db_session)
    company = await _eligible_account(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", title="CFO", email="dana@has-existing.com")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "batch", "migration_job": "M7", "accounts": [{"company_id": str(company), "mode": "new"}], "company_ids": [str(company)]})
    db_session.add(run)
    await db_session.flush()
    built = await batches.build(db_session, run, NOW)
    assert built["accounts"][0]["existing_contacts"][0]["email"] == "dana@has-existing.com"


# Monday's drafts.


async def test_drafts_only_for_accounts_prospecting_has_finished_or_that_had_enough(db_session):
    admin = await rakesh(db_session)
    rep = await make_user(db_session, role="ae", name="Pat", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    people = {}
    for status in ("planned", "held", "queued", "failed", "done", "skipped"):
        company = await make_account(db_session, name=f"{status} Co", domain=f"{status}-drafts.com", assigned_to_id=rep)
        people[status] = await make_prospect(db_session, company, first_name=status.title(), last_name="Lee", email=f"a@{status}-drafts.com", prospect_status="ready", email_grade="B", title="VP Services")
        db_session.add(MigrationAccountPlanRecord(company_id=company, owner_id=rep, mode="new", detail={}, status=status, tries=0, updated_at=NOW))
    # Prospecting fills in an account with an open deal, but that doesn't make it a cold campaign's (spec 31.13).
    in_a_deal = await make_account(db_session, name="Deal Co", domain="deal-drafts.com", assigned_to_id=rep)
    await make_prospect(db_session, in_a_deal, first_name="Dee", last_name="Lee", email="a@deal-drafts.com", prospect_status="ready", email_grade="B", title="VP Services")
    db_session.add(MigrationAccountPlanRecord(company_id=in_a_deal, owner_id=rep, mode="enrich", detail={"deal_stage": "demo_done"}, status="done", tries=0, updated_at=NOW))
    await db_session.flush()
    found = await monday_drafts._candidates(db_session)
    assert {person.id for person in found[rep]} == {people["done"], people["skipped"]}
    assert admin is not None


# The estimate.


async def test_the_estimate_counts_by_mode_and_rep_from_the_guards_with_the_ten_largest(db_session):
    admin = await rakesh(db_session)
    sam = await make_user(db_session, role="sdr", name="Sam", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    pat = await make_user(db_session, role="ae", name="Pat", email=f"{uuid.uuid4().hex[:6]}@beacon.li")

    async def plan(name, owner, mode, detail, status="planned", employees=None):
        company = await make_account(db_session, name=name, domain=f"{uuid.uuid4().hex[:8]}.com", assigned_to_id=owner)
        await db_session.execute(text("UPDATE companies SET employee_count = :employees WHERE id = :id"), {"employees": employees, "id": company})
        db_session.add(MigrationAccountPlanRecord(company_id=company, owner_id=owner, mode=mode, detail=detail, status=status, tries=0, updated_at=NOW))

    await plan("Skipper", sam, "skip", {}, status="skipped")
    await plan("Enricher", sam, "enrich", {"contacts": 4, "missing_emails": 2, "missing_mobiles": 3, "missing_linkedin": 1, "contacts_with_gaps": 4})
    await plan("Filler", pat, "fill", {"contacts": 2, "missing_mobiles": 1})
    await plan("Large", pat, "new", {"contacts": 0}, employees=5000)
    await plan("Already going", pat, "new", {"contacts": 0}, status="queued")
    for number in range(10):
        await plan(f"More {number}", sam, "new", {"contacts": 0})
    await db_session.flush()
    estimate = await estimates.build(db_session, await service.settings_of(db_session))
    side = estimate.part_1
    assert side.accounts == 15 and side.skip == 1 and side.enrich == 1 and side.fill == 1 and side.new == 12 and estimate.held.accounts == 0
    assert side.contacts_with_gaps == 4 and side.directors_missing_phone == 4
    # Twelve searches still to go, at 400 records and 6 Exa each, and an enrichment of 6 look-ups with no search.
    assert side.moltsets_records == 12 * 400 + 6 and side.exa_searches == 12 * 6
    # The fill can find 6 more and has one mobile to look up, the large account 12, and each of the other ten 8.
    assert side.moltsets_phone_tokens == 3 + (6 + 1) + 12 + 10 * 8 and side.hours_at_records_budget == 2.0 and side.days_at_exa_budget == 0.0
    assert side.fullenrich_credits == (2 + 3 * 10) + (6 + (6 + 1) * 10) + (12 + 12 * 10) + 10 * (8 + 8 * 10)
    assert len(side.largest) == 10 and side.largest[0].moltsets_records == 400 and "Enricher" not in {item.company for item in side.largest}
    rows = {item.name: item for item in side.by_rep}
    assert rows["Sam"].skip == 1 and rows["Sam"].enrich == 1 and rows["Sam"].new == 10 and rows["Pat"].new == 2 and rows["Pat"].fill == 1 and rows["Pat"].moltsets_records == 800
    assert (await service.overview(db_session, admin)).estimate.part_1.accounts == 15


async def test_with_nothing_planned_the_estimate_is_empty(db_session):
    estimate = await estimates.build(db_session, await service.settings_of(db_session))
    for side in (estimate.part_1, estimate.held):
        assert side.accounts == 0 and side.moltsets_records == 0 and side.largest == [] and side.by_rep == []
    assert estimate.export_31_oct["part_1"]["accounts"] == 312 and estimate.export_31_oct["left_out"]["skip_past"] == 791