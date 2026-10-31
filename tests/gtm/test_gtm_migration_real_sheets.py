"""The real rep sheets' shapes (handoff log, 2026-10-31 15:00), with made-up people: their headers, their blocks, their phone marks and their account lists."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from gtm.integrations.google_workspace import DriveEntry
from gtm.modules.migration import runner, service, sheets
from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.migration.schemas import ExistingFileChoice, ExistingFolder, ExistingImport
from gtm.modules.prospects.models import ProspectRecord
from tests.gtm.factories import make_account, make_user
from tests.gtm.test_gtm_migration_existing import FOLDER, NOW, XLSX, Folder, confirmed, tick
from tests.gtm.test_gtm_migration_jobs import job, sessions_of, workbook


@pytest.mark.parametrize(("headers", "wanted"), [
    (["Ph number", "Ph number (2)"], ["phone", "phone_2"]),
    (["Ph.no", "Ph.no (2)"], ["phone", "phone_2"]),
    (["Ph.number", "Ph.numer"], ["phone", "phone_2"]),
    (["Li profile"], ["linkedin_url"]),
    (["LI profile"], ["linkedin_url"]),
    (["Accounts"], ["company"]),
    (["Accounts Names"], ["company"]),
    (["Attendee"], ["full_name"]),
    (["Email hook"], [None]),
    (["Email Address", "Email hook"], ["email", None]),
    (["Phone", "Phone (2)"], ["phone", "phone_2"]),
    (["Ph.D"], [None]),
])  # fmt: skip
def test_the_real_headers(headers, wanted):
    assert list(sheets.detect(headers, existing=True).values()) == wanted


@pytest.mark.parametrize(("value", "wanted"), [
    ("d+1 925-899-8448", ("+19258998448", "direct")),
    ("m+1 650-779-4993", ("+16507794993", "mobile")),
    ("D+44 749 459 6403", ("+447494596403", "direct")),
    ("+1 650-779-4993", ("+16507794993", None)),
    ("ext 44", ("ext 44", None)),
])  # fmt: skip
def test_a_number_says_what_it_is(value, wanted):
    assert sheets.phone_number(value) == wanted


def test_a_tab_knows_each_rows_line_with_its_blank_lines():
    tab = sheets.tab_from("Contacts", [["Contact", "Email"], [], ["Ada", "a@x.com"], ["Bo", "b@x.com"], [None, ""], ["Cy", "c@y.com"]])
    assert [tab.number_of(position) for position in range(len(tab.rows))] == [3, 4, 6]


class OwnedFolder(Folder):
    def __init__(self, files: dict[str, tuple[str, str, Any]], owner: str | None = None) -> None:
        super().__init__(files)
        self.owner = owner

    async def list_folder(self, user_id, folder_id):
        return [DriveEntry(id=file_id, name=name, mime=mime, path=name, owner=self.owner) for file_id, (name, mime, _) in self.files.items()]


AMJ_CONTACTS = ["Contact", "Title", "Ph number", "Ph number", "Email", "Li profile"]
AMJ_NEW = ["Accounts", "Contact", "Title", "Ph number", "Ph number", "Email", "Li profile"]


def _person(first: str, title: str, domain: str | None, direct: str = "", mobile: str = "") -> list[str]:
    return [f"{first} Lee", title, direct, mobile, f"{first.lower()}@{domain}" if domain else "", f"https://www.linkedin.com/in/{first.lower()}-lee-real"]


def _amj_book() -> bytes:
    return workbook({
        "Accounts": [["Accounts Names", "", "Prospected"], [], ["Zuoraa", "", "Yes"], ["Tyler Technologies", "Mahesh", "Yes"], ["Nodomain Inc", "", "No"]],
        "Contacts ": [AMJ_CONTACTS, [],
                      _person("Ann", "VP Services", "zuoraa.com", "d+1 925-899-8448", "m+1 650-779-4993"), _person("Ben", "Director Delivery", None), [],
                      _person("Cal", "CEO", None), _person("Dee", "COO", "blackline-real.com", "d+1 415-205-0749"), [],
                      _person("Eve", "CFO", "tylertech.com")],
        "New - Contacts ": [AMJ_NEW, [],
                            ["Enfusion", *_person("Fay", "VP Services", "enfusion-real.com")], ["", *_person("Gus", "Director Delivery", "enfusion-real.com")], [],
                            ["", *_person("Hal", "VP Services", None)]],
        "Prospects research ": [["Account", "Prospect", "Email hook"], ["FloQast", "Ida Lee", "Ida, your milestone is a proof point."]],
        "Accounts - investors ": [["Account", "PE/Key investors"], ["Zuoraa", "Silver Lake"]],
    })  # fmt: skip


def _sept_book() -> bytes:
    return workbook({"Accounts ": [["Accounts", "Status"], ["Revalize", "WIP"]], "Prospects ": [["Account", "Prospect", "Title", "Email address", "Ph.no", "LI profile"], ["Nodomain Inc", "Jay Lee", "VP Services", "jay@nodomain.com", "m+1 614-915-2632", "https://www.linkedin.com/in/jay-lee-real"]]})


def _july_book() -> bytes:
    return workbook({"Accounts ": [["Accounts", "Investors"], ["Anaplan", "Thoma Bravo"]]})


async def _read_and_import(session, admin, google) -> dict[str, Any]:
    """What the page does: everything ticked but what starts as skipped, as each file was matched."""
    await service.read_existing_folder(session, admin, ExistingFolder(link=FOLDER), NOW)
    await tick(session, google)
    report = (await job(session, "M2b")).report
    choices = {}
    for item in report["files"]:
        tabs = [tab for tab in item["tabs"] if tab["role"] != "skip"]
        if tabs:
            choices[item["id"]] = ExistingFileChoice(rep_id=item["rep_id"], tabs={tab["name"]: {column["header"]: column["field"] for column in tab["columns"]} for tab in tabs}, roles={tab["name"]: tab["role"] for tab in tabs})
    await service.import_existing_folder(session, admin, ExistingImport(files=choices), NOW)
    await tick(session, google)
    return report


async def _company(session, domain: str) -> Any:
    return (await session.execute(text("SELECT id, name, domain, assigned_to_id, sdr_id, enrichment_cache FROM companies WHERE domain = :d"), {"d": domain})).first()


async def _contact(session, first: str) -> ProspectRecord | None:
    return await session.scalar(select(ProspectRecord).where(ProspectRecord.first_name == first, ProspectRecord.last_name == "Lee").execution_options(populate_existing=True))


async def test_the_real_workbooks_go_in_as_the_handoff_log_says(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="ae", name="Pravalika Jamalpur", email="pravalika@beacon.li")
    await db_session.commit()
    google = OwnedFolder({"amj": ("AMJ - Accounts/Prospects_Pravs ", XLSX, _amj_book()), "sept": ("Pravs - Sept Accounts", XLSX, _sept_book()), "july": ("Copy of Pravs_July Accounts ", XLSX, _july_book())}, owner="pravalika@beacon.li")
    report = await _read_and_import(db_session, admin, google)
    state = await job(db_session, "M2b")
    assert state.status == "done", state.stop_reason

    # Her files say "Pravs", so it's whose Drive they're in that says whose they are.
    assert {item["rep_id"] for item in report["files"]} == {str(rep)}
    tabs = {(item["id"], tab["name"]): tab for item in report["files"] for tab in item["tabs"]}
    assert tabs["amj", "Accounts"]["role"] == "accounts" and tabs["amj", "Contacts "]["role"] == "import" and tabs["amj", "Prospects research "]["role"] == "skip" and tabs["amj", "Accounts - investors "]["role"] == "skip"
    assert tabs["sept", "Accounts "]["role"] == "accounts" and tabs["july", "Accounts "]["role"] == "skip"

    # No account column: their own email says, else the rest of their block. A blank line ends a block.
    zuoraa = await _company(db_session, "zuoraa.com")
    assert zuoraa is not None and zuoraa.assigned_to_id == rep
    assert (await _contact(db_session, "Ann")).company_id == zuoraa.id and (await _contact(db_session, "Ben")).company_id == zuoraa.id
    blackline = await _company(db_session, "blackline-real.com")
    assert (await _contact(db_session, "Cal")).company_id == blackline.id and (await _contact(db_session, "Dee")).company_id == blackline.id

    # Phones: the mobile's the main one, the direct line sits beside it, and neither has its letter.
    ann = await _contact(db_session, "Ann")
    assert (ann.phone, ann.phone_type) == ("+16507794993", "mobile") and ann.additional_phones == [{"number": "+19258998448", "label": "direct"}]
    assert (await _contact(db_session, "Dee")).phone_type == "direct" and ann.linkedin_url == "https://www.linkedin.com/in/ann-lee-real"

    # An account written once per block fills down, and only until the blank line.
    enfusion = await _company(db_session, "enfusion-real.com")
    assert (await _contact(db_session, "Gus")).company_id == enfusion.id
    assert await _contact(db_session, "Hal") is None
    waiting = (await db_session.execute(text("SELECT count(*) FROM migration_unmatched_row WHERE data->>'first_name' = 'Hal'"))).scalar()
    assert waiting == 1

    # Account lists: a name links to the domain it starts, and adds no contact or stray company.
    tyler = await _company(db_session, "tylertech.com")
    assert tyler is not None and (await _contact(db_session, "Eve")).company_id == tyler.id
    assert (await db_session.execute(text("SELECT count(*) FROM companies WHERE name ILIKE 'Tyler Technologies'"))).scalar() == 0
    log = tyler.enrichment_cache["activity_log"]
    assert any("Column 2: Mahesh" in entry["message"] and "Prospected: Yes" in entry["message"] for entry in log)

    # A name nothing knows gets a placeholder for M8, unless a row shows its real domain first: Sept's contact does.
    nodomain = (await db_session.execute(text("SELECT domain, assigned_to_id FROM companies WHERE name ILIKE 'Nodomain%'"))).all()
    assert len(nodomain) == 1 and nodomain[0].domain == "nodomain.com" and nodomain[0].assigned_to_id == rep
    revalize = await _company(db_session, "revalize.unknown")
    assert revalize is not None and revalize.assigned_to_id == rep and "Status: WIP" in revalize.enrichment_cache["activity_log"][0]["message"]

    # And nothing from what's skipped.
    assert await _contact(db_session, "Ida") is None
    assert (await db_session.execute(text("SELECT count(*) FROM companies WHERE name = 'Anaplan' OR name = 'FloQast'"))).scalar() == 0
    assert (await _contact(db_session, "Ann")).enrichment_data.get("sheet_extra") in (None, {})


async def test_an_account_on_a_list_keeps_the_owner_it_has(db_session):
    admin = await confirmed(db_session)
    owner = await make_user(db_session, role="sdr", name="Someone Else", email="someone-else@beacon.li")
    await make_user(db_session, role="ae", name="Pravalika Jamalpur", email="pravalika@beacon.li")
    existing = await make_account(db_session, name="Zuoraa", domain="zuoraa.com", sdr_id=owner)
    await db_session.commit()
    google = OwnedFolder({"f1": ("Pravs list", XLSX, workbook({"Accounts": [["Accounts Names"], ["Zuoraa"]]}))}, owner="pravalika@beacon.li")
    await _read_and_import(db_session, admin, google)
    found = await _company(db_session, "zuoraa.com")
    assert found.id == existing and found.sdr_id == owner and found.assigned_to_id is None


async def test_undoing_a_list_takes_its_companies_and_notes_back(db_session):
    admin = await confirmed(db_session)
    await make_user(db_session, role="ae", name="Pravalika Jamalpur", email="pravalika@beacon.li")
    await db_session.commit()
    google = OwnedFolder({"f1": ("Pravs list", XLSX, workbook({"Accounts": [["Accounts", "Status"], ["Revalize", "WIP"]]}))}, owner="pravalika@beacon.li")
    await _read_and_import(db_session, admin, google)
    assert await _company(db_session, "revalize.unknown") is not None
    await service.undo_batch(db_session, admin, (await job(db_session, "M2b")).cursor["imported"]["f1"]["batch"], NOW)
    assert await _company(db_session, "revalize.unknown") is None


# The worker.


async def test_a_worker_that_died_mid_tick_doesnt_leave_jobs_running_for_long(db_session):
    admin = await confirmed(db_session)
    google = OwnedFolder({"f1": ("List", XLSX, workbook({"Accounts": [["Accounts"], ["Revalize"]]}))})
    await service.read_existing_folder(db_session, admin, ExistingFolder(link=FOLDER), NOW)
    state = await db_session.get(MigrationSettingsRecord, 1)
    # It took the lease and died: nothing runs while that's fresh, and the lease is minutes, not the length of a job.
    state.tick_until = NOW + runner.LEASE
    await db_session.commit()
    assert "skipped" in await tick(db_session, google)
    assert (await job(db_session, "M2b")).status == "running"
    assert runner.LEASE <= timedelta(minutes=5)
    # It's lapsed, so the next tick carries on from where that one got to.
    await tick(db_session, google, NOW + runner.LEASE + timedelta(seconds=1))
    assert (await job(db_session, "M2b")).status == "dry_run_done"
    assert (await db_session.get(MigrationSettingsRecord, 1, populate_existing=True)).tick_until is None


async def test_a_working_tick_keeps_its_lease_and_says_it_was_here(db_session, monkeypatch):
    import asyncio

    await confirmed(db_session)
    await db_session.execute(text("UPDATE migration_settings SET tick_until = :at, last_tick_at = NULL"), {"at": NOW})
    await db_session.commit()
    monkeypatch.setattr(runner, "RENEW_SECONDS", 0.01)
    renewing = asyncio.create_task(runner._keep_lease(sessions_of(db_session), NOW))
    await asyncio.sleep(0.2)
    renewing.cancel()
    await asyncio.gather(renewing, return_exceptions=True)
    state = await db_session.get(MigrationSettingsRecord, 1, populate_existing=True)
    assert state.tick_until >= NOW + runner.LEASE and state.last_tick_at >= NOW


async def test_the_page_can_tell_when_a_worker_last_ran(db_session):
    admin = await confirmed(db_session)
    assert (await service.overview(db_session, admin)).last_tick_at is None
    await tick(db_session, OwnedFolder({}))
    assert (await service.overview(db_session, admin)).last_tick_at is not None
