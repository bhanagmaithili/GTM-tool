"""M2 to M5 (spec 31.4 to 31.7), run the way the worker runs them: each job's dry run, then its real run, then Undo."""
from __future__ import annotations

import io
import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy import select, text

from gtm.modules.migration import dedupe, journal, runner, service, sheet_service, sheets, titles
from gtm.modules.migration.history_fields import classify_reply
from gtm.modules.migration.matching import Index, Person, is_shared, load_people, name_key, slug_of
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord, MigrationJobRecord, MigrationSettingsRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.schemas import MigrationSettingsChange, SnapshotConfirm
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.rules import history_hold
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user

NOW = datetime(2026, 11, 1, 22, 0)  # After both sheet deadlines, unless a test says otherwise.


def sessions_of(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


class FakeInstantly:
    def __init__(self, leads: list[dict[str, Any]] | None = None, emails: list[dict[str, Any]] | None = None, page: int = 2) -> None:
        self.all_leads, self.all_emails, self.page = leads or [], emails or [], page
        self.reads = 0
        self.fail: Exception | None = None

    async def campaigns(self) -> list[dict[str, Any]]:
        return [{"id": "camp-1", "name": "Q3 outbound"}]

    def _slice(self, items: list[dict[str, Any]], after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        self.reads += 1
        if self.fail:
            raise self.fail
        start = int(after or 0)
        end = start + self.page
        return items[start:end], str(end) if end < len(items) else None

    async def leads(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return self._slice(self.all_leads, after)

    async def emails(self, campaign_id: str, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
        return self._slice(self.all_emails, after)


async def admin_of(session) -> Actor:
    user = await make_user(session, role="admin", name="Rakesh V", email=f"{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="rakesh@beacon.li", name="Rakesh V", role="admin")


async def confirmed(session, when: datetime = NOW) -> Actor:
    admin = await admin_of(session)
    await service.confirm_snapshot(session, admin, SnapshotConfirm(note="Azure backup"), when)
    # These scenes are a handful of contacts, so any merge is a big share of them. The line has its own test.
    await service.change_settings(session, admin, MigrationSettingsChange(merge_stop_percent=100), when)
    return admin


async def tick(session, source: Any = None, when: datetime = NOW) -> dict[str, Any]:
    return await runner.tick(sessions_of(session), source if source is not None else FakeInstantly(), when)


async def job(session, key: str) -> MigrationJobRecord:
    return await session.get(MigrationJobRecord, key, populate_existing=True)


async def contact(session, contact_id: uuid.UUID) -> ProspectRecord | None:
    return await session.get(ProspectRecord, contact_id, populate_existing=True)


async def contact_count(session) -> int:
    return await session.scalar(text("SELECT count(*) FROM contacts"))


def workbook(tabs: dict[str, list[list[Any]]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for name, rows in tabs.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def upload(session, admin: Actor, rep: uuid.UUID, data: bytes, name: str = "sheet.xlsx", mappings: dict | None = None, when: datetime = NOW):
    view = sheet_service.preview(admin, name, data)
    wanted = mappings if mappings is not None else {tab.name: {column.header: column.field for column in tab.columns} for tab in view.tabs}
    return await sheet_service.import_sheet(session, admin, name, data, rep, wanted, when)


# Reading people and sheets


def test_how_people_are_matched():
    assert slug_of("https://www.linkedin.com/in/Ada-Lovelace/?trk=x") == "/in/ada-lovelace"
    assert slug_of("https://www.linkedin.com/sales/lead/ACwAAA,NAME") is None
    assert is_shared("info@acme.com") and is_shared("sales@acme.com") and not is_shared("ada@acme.com")
    assert name_key("Zoë", "O'Neil") == "zoe oneil" and name_key("Ada", "Lee 2") != name_key("Ada", "Lee 3") and name_key("Ada", "") is None and name_key("Unknown", "Person") is None


def test_titles_say_who_counts():
    assert titles.read("VP of Professional Services") == ("core", "economic_buyer")
    assert titles.read("CEO") == ("core", "economic_buyer")
    assert titles.read("Director, Implementation") == ("core", "champion")
    assert titles.read("Implementation Manager") == ("core", "champion")
    assert titles.read("Software Engineer") == ("adjacent", "adjacent")
    assert titles.director_or_above("Head of Delivery") and not titles.director_or_above("Implementation Manager")


def test_columns_are_recognised_from_common_headers():
    found = sheets.detect(["First Name", "Surname", "Job Title", "Company", "Website", "Work Email", "Mobile", "Phone", "LinkedIn URL", "Company LinkedIn", "Status", "Notes", "Last Contacted", "Lead score"])
    assert found == {
        "First Name": "first_name", "Surname": "last_name", "Job Title": "title", "Company": "company", "Website": "domain", "Work Email": "email", "Mobile": "mobile", "Phone": "phone",
        "LinkedIn URL": "linkedin_url", "Company LinkedIn": "linkedin_company_url", "Status": "status", "Notes": "notes", "Last Contacted": "last_contacted", "Lead score": None,
    }  # fmt: skip


def test_a_sheet_with_a_title_row_above_its_headers_and_two_tabs():
    data = workbook({"Team A": [["Ada's prospects"], [], ["Name", "Email", "Company"], ["Ada Lovelace", "ada@acme.com", "Acme"]], "Empty": [], "Team B": [["First", "Last", "Email"], ["Grace", "Hopper", "grace@acme.com"]]})
    tabs = sheets.read("x.xlsx", data)
    assert [(tab.name, len(tab.rows), tab.first_row) for tab in tabs] == [("Team A", 1, 4), ("Team B", 1, 2)]


def test_csv_and_bad_files():
    assert [len(tab.rows) for tab in sheets.read("x.csv", "Name;Email\nAda;a@b.co\n".encode())] == [1]
    with pytest.raises(Exception, match="Excel"):
        sheets.read("x.xlsx", b"not a workbook")
    with pytest.raises(Exception, match="xlsx or .csv"):
        sheets.read("x.pdf", b"%PDF")


def test_replies_are_read_from_what_they_wrote_not_what_they_quoted():
    assert classify_reply("Sounds good, send times.\n\nOn Tue, Ada wrote:\n> to unsubscribe click here") == "replied_positive"
    assert classify_reply("Please remove me from this list") == "opted_out"
    assert classify_reply("Not interested, thanks") == "replied_negative"
    assert classify_reply("I'm out of the office until Monday") == "out_of_office"
    assert classify_reply("") == "replied_positive"  # A person looks, and no campaign goes.


# M2


async def test_a_sheet_adds_people_fills_blanks_and_holds_what_it_cant_place(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="sdr", name="Sam")
    acme = await make_account(db_session, name="Acme Inc", domain="acme-m2.com")
    known = await make_prospect(db_session, acme, first_name="Dana", last_name="Lee", title="CFO", email="dana@acme-m2.com")
    await db_session.commit()
    data = workbook({"Sheet1": [
        ["First Name", "Last Name", "Title", "Company", "Website", "Email", "Mobile", "LinkedIn", "Status", "Notes", "Lead score"],
        ["Ada", "Lovelace", "VP Professional Services", "Acme", "https://www.acme-m2.com/about", "ada@acme-m2.com", "+1 555", "https://linkedin.com/in/ada-m2", "Replied", "Asked for Q1", 9],
        ["Dana", "Lee", "Finance Chief", "", "acme-m2.com", "dana@acme-m2.com", "+1 556", "", "", "", ""],
        ["Bob", "Builder", "Software Engineer", "Acme Inc.", "", "", "", "", "", "", ""],
        ["Nobody", "Here", "CEO", "Unknown Co", "unknown-co.com", "n@unknown-co.com", "", "", "", "", ""],
    ]})  # fmt: skip
    result = await upload(db_session, admin, rep, data)
    assert (result.rows, result.created, result.matched, result.unmatched, result.notes, result.conflicts) == (4, 2, 1, 1, 1, 1)

    ada = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == "ada@acme-m2.com"))
    assert (ada.source, ada.source_detail, ada.prospect_status, ada.persona_match, ada.buying_role, ada.email_source, ada.email_grade, ada.phone_source, ada.phone_type) == ("rep_sheet", "Sam/sheet.xlsx", "ready", "core", "economic_buyer", "rep_sheet", "B", "rep_sheet", "mobile")
    assert ada.enrichment_data["sheet_extra"] == {"Lead score": "9"} and ada.migration_batch_id is not None
    bob = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.first_name == "Bob"))
    assert (bob.persona_match, bob.prospect_status) == ("adjacent", "pending_review") and bob.email is None
    note = (await db_session.execute(text("SELECT type, source, content FROM activities WHERE contact_id = :id"), {"id": ada.id})).one()
    assert note.type == "note" and "Imported from Sam's sheet" in note.content and "Status: Replied" in note.content and "Notes: Asked for Q1" in note.content

    # A hand-entered value stays, and what the sheet said is kept beside it.
    dana = await contact(db_session, known)
    assert dana.title == "CFO" and dana.phone == "+1 556" and dana.enrichment_data["migration_conflicts"][0]["field"] == "title"

    held = (await db_session.scalars(select(MigrationUnmatchedRowRecord))).all()
    assert [(row.reason, row.data["email"]) for row in held] == [("No company in the CRM matches", "n@unknown-co.com")]
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'unknown-co.com'")) == 0


async def test_importing_the_same_sheet_twice_changes_nothing_more(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="sdr", name="Sam")
    await make_account(db_session, name="Acme", domain="acme-twice.com")
    await db_session.commit()
    data = workbook({"S": [["Name", "Email", "Website", "Notes"], ["Ada Lovelace", "ada@acme-twice.com", "acme-twice.com", "Hi"], ["Lost One", "l@nowhere-co.com", "nowhere-co.com", ""]]})
    await upload(db_session, admin, rep, data)
    before = await contact_count(db_session)
    second = await upload(db_session, admin, rep, data)
    assert (second.created, second.notes, second.unmatched) == (0, 0, 0) and await contact_count(db_session) == before
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE source = 'rep_sheet'")) == 1


async def test_a_sheet_needs_the_snapshot_and_only_takes_known_fields(db_session):
    admin = await admin_of(db_session)
    rep = await make_user(db_session, role="sdr")
    data = workbook({"S": [["Name", "Email"], ["Ada", "a@b.co"]]})
    with pytest.raises(Conflict, match="snapshot"):
        await upload(db_session, admin, rep, data)
    await service.confirm_snapshot(db_session, admin, SnapshotConfirm(note="Backup"), NOW)
    with pytest.raises(Exception, match="password"):
        await upload(db_session, admin, rep, data, mappings={"S": {"Name": "password"}})


async def test_a_tab_left_out_of_the_mapping_isnt_imported(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="sdr")
    await make_account(db_session, name="Acme", domain="acme-tabs.com")
    await db_session.commit()
    data = workbook({"Yes": [["Name", "Email", "Website"], ["Ada Lovelace", "ada@acme-tabs.com", "acme-tabs.com"]], "No": [["Name", "Email", "Website"], ["Bob Ross", "bob@acme-tabs.com", "acme-tabs.com"]]})
    result = await upload(db_session, admin, rep, data, mappings={"Yes": {"Name": "full_name", "Email": "email", "Website": "domain"}})
    assert result.created == 1


async def test_annie_places_or_discards_a_waiting_row(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="sdr", name="Sam")
    data = workbook({"S": [["Name", "Email", "Company"], ["Lost One", "lost@elsewhere-co.com", "Elsewhere"], ["Gone Away", "gone@elsewhere-co.com", "Elsewhere"]]})
    await upload(db_session, admin, rep, data)
    rows = (await db_session.scalars(select(MigrationUnmatchedRowRecord).order_by(MigrationUnmatchedRowRecord.row_number))).all()
    assert (await service.overview(db_session, admin)).unmatched_total == 2
    with pytest.raises(Conflict, match="still no company"):
        await sheet_service.retry_row(db_session, admin, rows[0].id, NOW)
    company = await make_account(db_session, name="Other Name", domain="other-name.com")
    await db_session.commit()
    await sheet_service.map_row(db_session, admin, rows[0].id, company, NOW)
    placed = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == "lost@elsewhere-co.com"))
    assert placed.company_id == company and rows[0].status == "placed"
    await sheet_service.discard_row(db_session, admin, rows[1].id, NOW)
    assert (await service.overview(db_session, admin)).unmatched_total == 0


# M3


def person(first: str, last: str, *, email: str | None = None, url: str | None = None, company: uuid.UUID | None = None, domain: str = "acme.com", activities: int = 0, created: datetime | None = None) -> Person:
    return Person(id=uuid.uuid4(), company_id=company or uuid.UUID(int=1), first_name=first, last_name=last, email=email, linkedin_url=url, created_at=created or datetime(2026, 1, 1), updated_at=None, domain=domain, activities=activities)


def test_same_name_with_different_linkedin_stays_two_people():
    plan = dedupe.plan_from([person("Ada", "Lee", url="https://linkedin.com/in/ada-1"), person("Ada", "Lee", url="https://linkedin.com/in/ada-2")])
    assert plan.groups == [] and plan.kept_apart == 1


def test_a_name_with_no_linkedin_cant_join_two_profiles_into_one():
    plan = dedupe.plan_from([person("Ada", "Lee", url="https://linkedin.com/in/ada-1"), person("Ada", "Lee"), person("Ada", "Lee", url="https://linkedin.com/in/ada-2")])
    assert sorted(len(group) for group in plan.groups) == [2] and plan.would_merge == 1


def test_a_shared_address_doesnt_merge_people_and_is_listed():
    plan = dedupe.plan_from([person("Ada", "Lee", email="info@acme.com"), person("Bob", "Ross", email=" INFO@acme.com ")])
    assert plan.groups == [] and plan.shared == ["info@acme.com"]


def test_the_survivor_has_most_activities_then_is_oldest():
    busy = person("Ada", "Lee", activities=5, created=datetime(2026, 6, 1))
    assert dedupe.survivor_of([person("Ada", "Lee", activities=1), busy]).id == busy.id
    old = person("Ada", "Lee", created=datetime(2020, 1, 1))
    assert dedupe.survivor_of([person("Ada", "Lee"), old]).id == old.id


def test_the_stop_lines_read_from_the_plan():
    group = [person("Ada", "Lee") for _ in range(3)]
    plan = dedupe.Plan(total=4, groups=[group])
    assert "over the 30% line" in plan.stop_reason(30, 25)
    assert plan.stop_reason(90, 25) is None
    assert "3 records" in plan.stop_reason(90, 2)


def test_a_merge_across_company_domains_needs_a_matching_linkedin_link():
    one, two = uuid.uuid4(), uuid.uuid4()
    by_email = [person("Ada", "Lee", email="ada@acme.com", company=one, domain="acme.com"), person("Ada", "Lee", email="ada@acme.com", company=two, domain="other.com")]
    plan = dedupe.plan_from(by_email)
    assert len(plan.groups) == 1 and dedupe.crosses_domains(plan.groups[0])
    assert "cross company domains" in plan.stop_reason(100, 100) or "crosses company domains" in plan.stop_reason(100, 100)
    assert plan.stop_reason(100, 100, cross_domain=False) is None
    assert plan.report()["across_domains"] == 1 and plan.report()["across_domains_list"][0]["domains"] == ["acme.com", "other.com"]
    moved = dedupe.plan_from([person("Ada", "Lee", url="https://linkedin.com/in/ada", company=one, domain="acme.com"), person("Ada", "Lee", url="https://linkedin.com/in/ada", company=two, domain="other.com")])
    assert len(moved.groups) == 1 and not dedupe.crosses_domains(moved.groups[0]) and moved.stop_reason(100, 100) is None
    same = dedupe.plan_from([person("Ada", "Lee", email="ada@acme.com"), person("Ada", "Lee", email="ada@acme.com")])
    assert not dedupe.crosses_domains(same.groups[0])
    # One LinkedIn match doesn't vouch for a third domain joined only by an address.
    three = dedupe.plan_from([person("Ada", "Lee", email="a@x.com", url="https://linkedin.com/in/ada", company=one, domain="acme.com"), person("Ada", "Lee", url="https://linkedin.com/in/ada", company=two, domain="other.com"), person("Ada", "Lee", email="a@x.com", company=uuid.uuid4(), domain="third.com")])
    assert len(three.groups) == 1 and dedupe.crosses_domains(three.groups[0])


def test_an_index_finds_someone_through_an_address_merged_into_them():
    survivor = person("Ada", "Lee", email="ada@acme.com")
    survivor.merged_from = [{"id": "x", "email": "old@acme.com", "linkedin_url": "https://linkedin.com/in/ada-old"}]
    index = Index([survivor])
    assert index.find(email="old@acme.com") is survivor and index.find(slug="/in/ada-old") is survivor
    assert index.find(email="info@acme.com") is None


async def _duplicates(session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    """Two records of one person with references on both, including one in a two-part key."""
    company = await make_account(session, name="Acme", domain="acme-m3.com")
    deal = await make_deal(session, company, name="Acme deal")
    keep = await make_prospect(session, company, first_name="Dana", last_name="Lee", email="dana@acme-m3.com", linkedin_url="https://linkedin.com/in/dana-m3", phone=None, title="VP Services")
    gone = await make_prospect(session, company, first_name="Dana", last_name="Lee", email="d.lee@acme-m3.com", phone="+1 555", title="COO", do_not_contact=True, do_not_contact_reason="Asked")
    for contact_id, count in ((keep, 2), (gone, 1)):
        for _ in range(count):
            await session.execute(text("INSERT INTO activities (id, type, contact_id, created_at) VALUES (:id, 'call', :c, :at)"), {"id": uuid.uuid4(), "c": contact_id, "at": NOW - timedelta(days=200)})
    await session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id) VALUES (:d, :a), (:d, :b)"), {"d": deal, "a": keep, "b": gone})
    await session.execute(text("INSERT INTO tasks (id, entity_type, entity_id, title, created_at, updated_at) VALUES (:id, 'contact', :c, 'Call', :at, :at)"), {"id": uuid.uuid4(), "c": gone, "at": NOW})
    await session.commit()
    return company, deal, keep, gone


async def test_a_merge_moves_everything_keeps_the_copy_and_undo_splits_it_exactly(db_session):
    admin = await confirmed(db_session)
    company, deal, keep, gone = await _duplicates(db_session)
    gone_before = await journal.read_row(db_session, "contacts", {"id": str(gone)})
    keep_before = await journal.read_row(db_session, "contacts", {"id": str(keep)})
    await tick(db_session)

    assert (await job(db_session, "M3")).status == "done" and (await job(db_session, "M3")).report["merged_groups"] == 1
    assert await contact(db_session, gone) is None
    survivor = await contact(db_session, keep)
    assert survivor.phone == "+1 555" and survivor.title == "VP Services" and survivor.do_not_contact is True and survivor.do_not_contact_reason == "Asked"
    assert survivor.merged_from[0]["id"] == str(gone) and survivor.merged_from[0]["email"] == "d.lee@acme-m3.com"
    assert {item["field"] for item in survivor.enrichment_data["migration_conflicts"]} == {"email", "title"}
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'call'"), {"c": keep}) == 3
    assert await db_session.scalar(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d"), {"d": deal}) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE entity_id = :c"), {"c": keep}) == 1

    # The later jobs ran in the same tick, so they come off first, newest to oldest.
    for key in ("M5", "M4", "M3"):
        for batch in (await db_session.scalars(select(MigrationBatchRecord).where(MigrationBatchRecord.job_key == key))).all():
            await service.undo_batch(db_session, admin, batch.id, NOW)
    assert (await job(db_session, "M3")).status == "stopped"  # Or the next tick would merge them again.
    # Exactly as they were, except the counter a trigger bumps on every write, so an edit form left open still notices.
    def same(row: dict[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in row.items() if name != "version"}

    assert same(await journal.read_row(db_session, "contacts", {"id": str(gone)})) == same(gone_before)
    assert same(await journal.read_row(db_session, "contacts", {"id": str(keep)})) == same(keep_before)
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'call'"), {"c": gone}) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d"), {"d": deal}) == 2
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE entity_id = :c"), {"c": gone}) == 1
    await tick(db_session)
    assert await contact(db_session, gone) is not None


async def test_the_dedupe_waits_for_the_first_pass_of_sheets(db_session):
    saturday_morning = datetime(2026, 10, 31, 15, 0)
    admin = await confirmed(db_session, saturday_morning)
    _, _, _, gone = await _duplicates(db_session)
    await tick(db_session, when=saturday_morning)
    assert (await job(db_session, "M3")).status == "not_started" and await contact(db_session, gone) is not None
    assert (await job(db_session, "M2")).status == "running"
    await service.sheets_are_in(db_session, admin, saturday_morning)
    await tick(db_session, when=saturday_morning)
    assert (await job(db_session, "M3")).status == "done" and await contact(db_session, gone) is None


async def test_the_stop_lines_start_where_rakesh_set_them(db_session):
    view = await service.overview(db_session, await admin_of(db_session))
    assert view.merge_stop_percent == 25 and view.merge_stop_group == 5 and view.merge_stop_cross_domain is True


async def test_a_merge_across_domains_stops_the_job_and_with_the_stop_off_stays_unmerged(db_session):
    admin = await confirmed(db_session)
    first = await make_account(db_session, name="Acme", domain="acme-cross.com")
    second = await make_account(db_session, name="Other", domain="other-cross.com")
    # The database keeps one contact per address, so it takes a stray space for two companies to hold the same one.
    one = await make_prospect(db_session, first, first_name="Ada", last_name="Lee", email="ada@shared-domain.example")
    two = await make_prospect(db_session, second, first_name="Ada", last_name="Lee", email=" ada@shared-domain.example")
    await tick(db_session)
    state = await job(db_session, "M3")
    assert state.status == "stopped" and "crosses company domains" in state.stop_reason and state.report["across_domains"] == 1
    assert await contact(db_session, one) is not None and await contact(db_session, two) is not None
    await service.change_settings(db_session, admin, MigrationSettingsChange(merge_stop_cross_domain=False), NOW)
    await service.resume(db_session, admin, "M3", NOW)
    await tick(db_session)
    state = await job(db_session, "M3")
    assert state.status == "done" and state.counts["held_across_domains"] == 1
    assert await contact(db_session, one) is not None and await contact(db_session, two) is not None


async def test_a_dry_run_over_the_line_stops_and_merges_nothing(db_session):
    admin = await confirmed(db_session)
    _, _, _, gone = await _duplicates(db_session)
    await service.change_settings(db_session, admin, MigrationSettingsChange(merge_stop_percent=1), NOW)
    await tick(db_session)
    state = await job(db_session, "M3")
    assert state.status == "stopped" and "over the 1% line" in state.stop_reason and state.report["would_merge"] == 1 and await contact(db_session, gone) is not None
    await service.change_settings(db_session, admin, MigrationSettingsChange(merge_stop_percent=100), NOW)
    await service.resume(db_session, admin, "M3", NOW)
    await tick(db_session)
    assert (await job(db_session, "M3")).status == "done" and await contact(db_session, gone) is None


async def test_one_person_who_moved_jobs(db_session):
    await confirmed(db_session)
    old = await make_account(db_session, name="Old Co", domain="old-co.com")
    await make_deal(db_session, old, name="Live deal", stage="qualified")
    new = await make_account(db_session, name="New Co", domain="new-co.com")
    keep = await make_prospect(db_session, old, first_name="Sam", last_name="Hill", linkedin_url="https://linkedin.com/in/sam-hill", title="VP Services")
    moved = await make_prospect(db_session, new, first_name="Sam", last_name="Hill", linkedin_url="https://www.linkedin.com/in/SAM-HILL/", title="SVP Services")
    await db_session.execute(text("UPDATE contacts SET updated_at = :late WHERE id = :id"), {"late": NOW, "id": moved})
    await db_session.execute(text("UPDATE contacts SET updated_at = :early, created_at = :early WHERE id = :id"), {"early": NOW - timedelta(days=99), "id": keep})
    await db_session.commit()
    await tick(db_session)
    person_now = await contact(db_session, keep)
    assert person_now.company_id == new and await contact(db_session, moved) is None
    assert person_now.past_companies[0]["name"] == "Old Co"
    signal = (await db_session.execute(text("SELECT source, type, domain, contact_id FROM intent_signal WHERE contact_id = :c"), {"c": keep})).one()
    assert (signal.source, signal.type, signal.domain) == ("migration", "champion_moved", "new-co.com")


async def test_running_the_dedupe_again_finds_nothing(db_session):
    await confirmed(db_session)
    await _duplicates(db_session)
    await tick(db_session)
    assert dedupe.plan_from(await load_people(db_session)).groups == []


# M4


def lead(email: str, **fields: Any) -> dict[str, Any]:
    return {"id": f"lead-{email}", "email": email, "first_name": "Lead", "last_name": email.split("@")[0], "status": 3, **fields}


def sent(email: str, at: datetime, key: str, **fields: Any) -> dict[str, Any]:
    return {"id": key, "lead": email, "timestamp_email": at.isoformat() + "Z", "subject": "Hello", "from_address_email": "rep@beacon-mail.co", "to_address_email_list": [email], "eaccount": "rep@beacon-mail.co", "step": "0_1_0", "thread_id": "t-1", "ue_type": 1, "message_id": f"<{key}@x>", **fields}


def reply(email: str, at: datetime, key: str, body: str) -> dict[str, Any]:
    return {**sent(email, at, key), "ue_type": 2, "from_address_email": email, "body": {"text": body}}


async def _history_scene(session) -> dict[str, uuid.UUID]:
    company = await make_account(session, name="Acme", domain="acme-m4.com")
    owner = await make_user(session, role="ae", name="Owner")
    await session.execute(text("UPDATE companies SET assigned_to_id = :o WHERE id = :c"), {"o": owner, "c": company})
    people = {"owner": owner, "company": company}
    for name in ("quiet", "bounced", "out", "cross", "warm", "recent", "shelved"):
        people[name] = await make_prospect(session, company, first_name=name.title(), last_name="Person", email=f"{name}@acme-m4.com", assigned_to_id=owner)
    await session.commit()
    return people


async def test_campaign_history_becomes_activities_suppression_and_cool_down(db_session):
    await confirmed(db_session)
    people = await _history_scene(db_session)
    source = FakeInstantly(
        leads=[
            lead("quiet@acme-m4.com"), lead("bounced@acme-m4.com", status=-1), lead("out@acme-m4.com", status=-2, email_open_count=4, timestamp_last_open="2026-05-02T10:00:00Z"), lead("cross@acme-m4.com"), lead("warm@acme-m4.com"),
            lead("recent@acme-m4.com"), lead("brandnew@acme-m4.com", job_title="Head of Delivery"), lead("stranger@nowhere-m4.com"), lead("shelved@acme-m4.com", lt_interest_status=-1),
        ],
        emails=[
            sent("quiet@acme-m4.com", datetime(2026, 5, 1), "e1"), sent("cross@acme-m4.com", datetime(2026, 6, 1), "e2"), reply("cross@acme-m4.com", datetime(2026, 6, 2), "e3", "Not interested, thanks"),
            sent("warm@acme-m4.com", datetime(2026, 8, 20), "e4"), reply("warm@acme-m4.com", datetime(2026, 9, 1), "e5", "Yes, let's talk next week"), sent("recent@acme-m4.com", NOW - timedelta(days=5), "e6"),
            sent("quiet@acme-m4.com", datetime(2026, 2, 1), "e0"), sent("shelved@acme-m4.com", datetime(2026, 6, 1), "e7"),
        ],
    )  # fmt: skip
    await tick(db_session, source)

    state = await job(db_session, "M4")
    assert state.status == "done"
    assert (state.report["leads"], state.report["would_create"], state.report["would_hold_no_company"], state.report["would_mark_bounced"], state.report["would_suppress_unsubscribed"]) == (9, 1, 1, 1, 1)
    assert state.counts["contacts_created"] == 1 and state.counts["held_no_company"] == 1 and state.counts["before_april"] == 1

    quiet = await contact(db_session, people["quiet"])
    assert (quiet.touch_count, quiet.last_channel, quiet.history_outcome, quiet.do_not_contact, quiet.cooldown_until) == (1, "email", "no_reply", False, None)
    activity = (await db_session.execute(text("SELECT source, type, metadata, email_subject FROM activities WHERE contact_id = :c"), {"c": people["quiet"]})).one()
    assert (activity.source, activity.type, activity.email_subject) == ("instantly", "email", "Hello")
    assert (activity.metadata["campaign_name"], activity.metadata["step"], activity.metadata["sending_address"], activity.metadata["event"], activity.metadata["thread_id"]) == ("Q3 outbound", 2, "rep@beacon-mail.co", "sent", "t-1")

    bounced = await contact(db_session, people["bounced"])
    assert (bounced.email_status, bounced.history_outcome, bounced.do_not_contact) == ("bounced", "bounced", False)
    out = await contact(db_session, people["out"])
    assert (out.do_not_contact, out.history_outcome) == (True, "opted_out") and "Opted out" in out.do_not_contact_reason
    opened = await db_session.scalar(text("SELECT metadata FROM activities WHERE contact_id = :c AND metadata->>'event' = 'opened'"), {"c": people["out"]})
    assert opened["open_reliable"] is False and not out.touch_count
    cross = await contact(db_session, people["cross"])
    assert (cross.do_not_contact, cross.history_outcome, cross.touch_count) == (True, "replied_negative", 2) and "Negative reply" in cross.do_not_contact_reason
    # Instantly's -1 comes from auto-replies too, so on its own it doesn't suppress anyone.
    shelved = await contact(db_session, people["shelved"])
    assert (shelved.do_not_contact, shelved.history_outcome) == (False, "no_reply")

    recent = await contact(db_session, people["recent"])
    assert recent.cooldown_until == (NOW - timedelta(days=5) + timedelta(days=30)).date()
    assert "cool-down" in history_hold(recent, NOW)

    warm = await contact(db_session, people["warm"])
    assert warm.history_outcome == "replied_positive" and "follow up personally" in history_hold(warm, NOW)
    task = (await db_session.execute(text("SELECT title, assigned_to_id, action_payload, recommended_action FROM tasks WHERE entity_id = :c"), {"c": people["warm"]})).one()
    assert task.title == "Follow up personally: Warm Person" and task.assigned_to_id == people["owner"] and task.recommended_action == "follow_up_personally" and task.action_payload["activity_id"]

    fresh = await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == "brandnew@acme-m4.com"))
    assert (fresh.source, fresh.source_detail, fresh.company_id, fresh.assigned_to_id, fresh.title) == ("instantly", "Q3 outbound", people["company"], people["owner"], "Head of Delivery")
    held = await db_session.scalar(select(MigrationUnmatchedRowRecord).where(MigrationUnmatchedRowRecord.file_name == "Instantly"))
    assert held.data["email"] == "stranger@nowhere-m4.com"
    rep = next(item for item in state.report["by_rep"] if item["name"] == "Owner")
    assert rep["suppressed"] == 2 and rep["bounced"] == 1 and rep["cool_down"] == 1


async def test_the_history_import_runs_once_and_undo_takes_it_back(db_session):
    admin = await confirmed(db_session)
    people = await _history_scene(db_session)
    leads = [lead("quiet@acme-m4.com", status=-2)]
    emails = [sent("quiet@acme-m4.com", datetime(2026, 5, 1), "e1")]
    await tick(db_session, FakeInstantly(leads, emails))
    count = await db_session.scalar(text("SELECT count(*) FROM activities"))
    count_history = await db_session.scalar(text("SELECT count(*) FROM activities WHERE external_source = 'instantly_history'"))
    assert count_history == 2

    # Running it all again finds it's all there.
    state = await job(db_session, "M4")
    state.status, state.cursor, state.report = "not_started", {}, {}
    await db_session.commit()
    await tick(db_session, FakeInstantly(leads, emails))
    assert await db_session.scalar(text("SELECT count(*) FROM activities")) == count

    batches = (await db_session.scalars(select(MigrationBatchRecord).where(MigrationBatchRecord.job_key == "M4"))).all()
    for batch in batches:
        await service.undo_batch(db_session, admin, batch.id, NOW)
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE external_source = 'instantly_history'")) == 0
    back = await contact(db_session, people["quiet"])
    assert (back.do_not_contact, back.history_outcome, back.touch_count) == (False, None, None)

    # Resuming reads it all again, rather than thinking it's already finished.
    await service.resume(db_session, admin, "M4", NOW)
    await tick(db_session, FakeInstantly(leads, emails))
    assert (await job(db_session, "M4")).status == "done"
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE external_source = 'instantly_history'")) == count_history
    assert (await contact(db_session, people["quiet"])).do_not_contact is True


async def test_mail_the_personal_sync_already_holds_finds_its_contact(db_session):
    await confirmed(db_session)
    people = await _history_scene(db_session)
    activity = uuid.uuid4()
    await db_session.execute(text("INSERT INTO activities (id, type, source, email_message_id, email_from, email_to, metadata, created_at) VALUES (:id, 'email', 'personal_email_sync', '<g1>', 'rep@beacon.li', 'quiet@acme-m4.com, other@x.co', '{\"gmail_thread_id\": \"g-t\"}', :at)"), {"id": activity, "at": datetime(2026, 7, 1)})
    await db_session.commit()
    await tick(db_session, FakeInstantly())
    assert await db_session.scalar(text("SELECT contact_id FROM activities WHERE id = :id"), {"id": activity}) == people["quiet"]
    assert (await job(db_session, "M4")).counts["gmail_linked"] == 1
    assert (await contact(db_session, people["quiet"])).touch_count == 1


async def test_instantly_being_down_stops_after_five_goes_and_a_slowdown_doesnt_count(db_session):
    from gtm.modules.migration.history import SourceBusy

    await confirmed(db_session)
    source = FakeInstantly([lead("a@b-m4.com")])
    source.fail = SourceBusy()
    await tick(db_session, source)
    assert (await job(db_session, "M4")).status == "not_started" and not (await job(db_session, "M4")).cursor.get("errors")
    source.fail = RuntimeError("Instantly API error 500")
    for _ in range(5):
        await tick(db_session, source)
    state = await job(db_session, "M4")
    assert state.status == "stopped" and "5 times" in state.stop_reason


async def test_someone_who_bounced_and_opted_out_is_both(db_session):
    await confirmed(db_session)
    people = await _history_scene(db_session)
    bounce = lead("bounced@acme-m4.com", status=-1)
    await tick(db_session, FakeInstantly([bounce], [reply("bounced@acme-m4.com", datetime(2026, 6, 2), "b1", "Please remove me from this list")]))
    both = await contact(db_session, people["bounced"])
    assert (both.email_status, both.do_not_contact, both.history_outcome) == ("bounced", True, "opted_out")


async def test_what_it_has_read_so_far_is_saved_as_it_goes(db_session):
    await confirmed(db_session)
    await _history_scene(db_session)
    source = FakeInstantly([lead("quiet@acme-m4.com"), lead("bounced@acme-m4.com"), lead("out@acme-m4.com")], page=1)
    await tick(db_session, source)
    await db_session.commit()
    saved = await db_session.scalar(text("SELECT counts->>'leads' FROM migration_job WHERE key = 'M4'"))
    assert saved == "3"


async def test_with_no_instantly_the_job_says_so(db_session):
    await confirmed(db_session)
    await runner.tick(sessions_of(db_session), None, NOW)
    state = await job(db_session, "M4")
    assert state.status == "stopped" and "isn't connected" in state.stop_reason


# M5


async def _rep_account(session, name: str, *, role: str = "sdr", owner: uuid.UUID | None = None) -> tuple[uuid.UUID, uuid.UUID]:
    rep = owner or await make_user(session, role=role, name=f"{name} rep")
    company = await make_account(session, name=name, domain=f"{name.lower().replace(' ', '-')}.com")
    await session.execute(text("UPDATE companies SET sdr_id = :o WHERE id = :c"), {"o": rep, "c": company})
    return company, rep


async def _ready(session, company: uuid.UUID, name: str, title: str, *, role: str, email: bool = True, phone: bool = True) -> uuid.UUID:
    return await make_prospect(session, company, first_name=name, last_name="Ready", title=title, email=f"{name.lower()}.{company.hex[:6]}@x-m5.com" if email else None, phone="+1 555" if phone else None, linkedin_url=f"https://linkedin.com/in/{name.lower()}-{company.hex[:6]}", prospect_status="ready", buying_role=role, persona_match="core")


async def plan_of(session, company: uuid.UUID) -> MigrationAccountPlanRecord | None:
    return await session.get(MigrationAccountPlanRecord, company, populate_existing=True)


async def _in_stage(session, name: str, stage: str, **fields) -> uuid.UUID:
    company, _ = await _rep_account(session, name)
    await make_deal(session, company, name=f"{name} deal", stage=stage, **fields)
    return company


async def test_what_prospecting_does_on_each_account_by_how_many_contacts_it_has(db_session):
    await confirmed(db_session)
    # Three contacts with nothing missing: no Studio call.
    full, _ = await _rep_account(db_session, "Full Co")
    await _ready(db_session, full, "Buyer", "VP Services", role="economic_buyer")
    await _ready(db_session, full, "Champ", "Director Implementation", role="champion")
    await _ready(db_session, full, "Third", "Implementation Manager", role="adjacent")
    # Three contacts, an email and a Director's mobile missing: enrichment only.
    gaps, _ = await _rep_account(db_session, "Gaps Co")
    await _ready(db_session, gaps, "Buyer", "VP Services", role="economic_buyer")
    await _ready(db_session, gaps, "Champ", "Director Implementation", role="champion", phone=False)
    await _ready(db_session, gaps, "Third", "Implementation Manager", role="adjacent", email=False)
    # All that's missing is a phone nobody would look up. It counts as a gap, and there's nothing to send.
    quiet, _ = await _rep_account(db_session, "Quiet Co")
    await _ready(db_session, quiet, "One", "VP Services", role="economic_buyer")
    await _ready(db_session, quiet, "Two", "Director Implementation", role="champion")
    await _ready(db_session, quiet, "Three", "Implementation Manager", role="adjacent", phone=False)
    # One or two contacts: find more.
    thin, _ = await _rep_account(db_session, "Thin Co")
    await _ready(db_session, thin, "Buyer", "VP Services", role="economic_buyer")
    # None at all.
    empty, _ = await _rep_account(db_session, "Empty Co")
    # People with no status yet are read from their titles, and what's suppressed doesn't count.
    reads, _ = await _rep_account(db_session, "Reads Co")
    first = await make_prospect(db_session, reads, first_name="Vee", title="VP Professional Services", email="vee@reads-co.com", phone="+1")
    await make_prospect(db_session, reads, first_name="Dee", title="Director of Delivery", email="dee@reads-co.com")
    await make_prospect(db_session, reads, first_name="Em", title="Implementation Manager", email="em@reads-co.com")
    other = await make_prospect(db_session, reads, first_name="Off", title="Software Engineer", email="off@reads-co.com")
    gone = await make_prospect(db_session, reads, first_name="Out", title="CEO", email="out@reads-co.com", do_not_contact=True)
    await db_session.commit()

    await tick(db_session)
    state = await job(db_session, "M5")
    assert state.status == "done"
    assert ((await plan_of(db_session, full)).mode, (await plan_of(db_session, full)).status) == ("skip", "skipped")
    gaps_plan = await plan_of(db_session, gaps)
    assert (gaps_plan.mode, gaps_plan.status, gaps_plan.detail["missing_emails"], gaps_plan.detail["missing_mobiles"], gaps_plan.detail["contacts_with_gaps"]) == ("enrich", "planned", 1, 1, 2)
    assert ((await plan_of(db_session, quiet)).mode, (await plan_of(db_session, quiet)).status) == ("enrich", "skipped")
    thin_plan = await plan_of(db_session, thin)
    assert (thin_plan.mode, thin_plan.status, thin_plan.detail["contacts"]) == ("fill", "planned", 1)
    assert ((await plan_of(db_session, empty)).mode, (await plan_of(db_session, empty)).status) == ("new", "planned")
    reads_plan = await plan_of(db_session, reads)
    assert (reads_plan.mode, reads_plan.detail["contacts"]) == ("enrich", 4)
    assert (await contact(db_session, first)).prospect_status == "ready" and (await contact(db_session, first)).buying_role == "economic_buyer"
    assert (await contact(db_session, other)).prospect_status == "pending_review"
    assert (await contact(db_session, gone)).prospect_status is None
    assert state.report["eligible"] == 6 and {"name": "Thin Co rep", "new": 0, "fill": 1, "enrich": 0, "skip": 0} in state.report["by_rep"]


async def test_which_accounts_prospecting_may_run_for(db_session):
    await confirmed(db_session)
    allowed = {stage: await _in_stage(db_session, f"Open {stage}", stage) for stage in ("demo_scheduled", "demo_done", "qualified_lead", "new_stage_18")}
    no_deal, _ = await _rep_account(db_session, "No Deal Co")
    late = [await _in_stage(db_session, f"Late {stage}", stage) for stage in ("poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "workshop", "msa_review", "closed_won")]
    past = [await _in_stage(db_session, f"Past {stage}", stage) for stage in ("reprospect", "nurture", "on_hold", "backlog", "cold", "closed_lost", "not_a_fit", "churned")]
    trashed, _ = await _rep_account(db_session, "Trash Co")
    trashed_deal = await make_deal(db_session, trashed, name="Binned")
    await db_session.execute(text("UPDATE deals SET deleted_at = :at WHERE id = :d"), {"at": NOW, "d": trashed_deal})
    parked = []
    for status in ("not_a_fit", "cold", "dnd", "reach_out_later"):
        company, _ = await _rep_account(db_session, f"Parked {status}")
        await db_session.execute(text("UPDATE companies SET account_status = :s WHERE id = :c"), {"s": status, "c": company})
        parked.append(company)
    # The account's status only counts when there's no deal, and the most advanced open deal decides.
    working, _ = await _rep_account(db_session, "Working Co")
    await db_session.execute(text("UPDATE companies SET account_status = 'cold' WHERE id = :c"), {"c": working})
    await make_deal(db_session, working, name="Working deal", stage="demo_done")
    moved_on = await _in_stage(db_session, "Moved On Co", "demo_done")
    await make_deal(db_session, moved_on, name="Further along", stage="poc_wip")
    second_try = await _in_stage(db_session, "Second Try Co", "closed_lost")
    await make_deal(db_session, second_try, name="Trying again", stage="demo_scheduled")
    # An open deal is enough without an owner on the account. The deal's owners count.
    deal_ae = await make_user(db_session, role="ae", name="Deal AE")
    deal_only = await make_account(db_session, name="Deal Only Co", domain="deal-only-co.com")
    await make_deal(db_session, deal_only, name="Deal only", stage="qualified_lead", assigned_to_id=deal_ae)
    # A Marketing lead counts as no deal: any past deal beside it makes the account past, and a live one decides.
    lead_past = await _in_stage(db_session, "Lead Past Co", "on_hold")
    await make_deal(db_session, lead_past, name="New lead", stage="new_stage_18")
    lead_live = await _in_stage(db_session, "Lead Live Co", "new_stage_18")
    await make_deal(db_session, lead_live, name="Live one", stage="demo_done")
    # A Marketing lead needs someone on it: the account or its deal, and a rep rather than anyone else.
    mql_owned = await make_account(db_session, name="Owned Lead Co", domain="owned-lead-co.com")
    await make_deal(db_session, mql_owned, name="Owned lead", stage="new_stage_18", assigned_to_id=deal_ae)
    mql_nobody = await make_account(db_session, name="Nobody Lead Co", domain="nobody-lead-co.com")
    await make_deal(db_session, mql_nobody, name="Nobody's lead", stage="new_stage_18")
    head_lead = await make_user(db_session, role="sales_head", name="Lead Head")
    mql_head = await make_account(db_session, name="Head Lead Co", domain="head-lead-co.com")
    await make_deal(db_session, mql_head, name="Head's lead", stage="new_stage_18", assigned_to_id=head_lead)
    # And these are left out as they always were.
    agency, _ = await _rep_account(db_session, "Agency Co", role="agency")
    head, _ = await _rep_account(db_session, "Head Co", role="sales_head")
    unowned = await make_account(db_session, name="Nobody Co", domain="nobody-co.com")
    blocked, _ = await _rep_account(db_session, "Blocked Co")
    await db_session.execute(text("UPDATE companies SET disposition = 'do_not_target' WHERE id = :c"), {"c": blocked})
    unknown, _ = await _rep_account(db_session, "Mystery Co")
    await db_session.execute(text("UPDATE companies SET domain = 'mystery.unknown' WHERE id = :c"), {"c": unknown})
    await db_session.commit()

    await tick(db_session)
    state = await job(db_session, "M5")
    for stage, company in allowed.items():
        plan = await plan_of(db_session, company)
        assert plan is not None and plan.detail["deal_stage"] == stage, stage
    assert (await plan_of(db_session, no_deal)).detail["deal_stage"] is None
    for company in (working, second_try, deal_only, mql_owned):
        assert await plan_of(db_session, company) is not None
    assert (await plan_of(db_session, lead_live)).detail["deal_stage"] == "demo_done"
    deal_plan = await plan_of(db_session, deal_only)
    assert deal_plan.owner_id == deal_ae and deal_plan.detail["owners"] == [str(deal_ae)]
    for company in (*late, *past, trashed, *parked, moved_on, agency, head, unowned, blocked, unknown, mql_nobody, mql_head, lead_past):
        assert await plan_of(db_session, company) is None
    reasons = state.report["left_out_by_reason"]
    assert reasons["skip_late_stage"] == 8 and reasons["skip_past"] == 14 and reasons["skip_unassigned"] == 2
    assert reasons["agency"] == 1 and reasons["owner_not_ae_or_sdr"] == 2 and reasons["do_not_target"] == 1 and reasons["unknown_domain"] == 1


async def test_confirming_m0_only_does_m0_and_m1_and_nothing_merges_until_the_sheets_are_in(db_session):
    saturday_night = datetime(2026, 11, 1, 4, 30)
    await confirmed(db_session, saturday_night)
    company, _ = await _rep_account(db_session, "Twice Co")
    for email in ("one@twice-co.com", "two@twice-co.com"):
        await make_prospect(db_session, company, first_name="Same", last_name="Person", title="VP Services", email=email, linkedin_url="https://linkedin.com/in/same-person")
    await db_session.commit()
    await tick(db_session, when=saturday_night)
    assert (await job(db_session, "M0")).status == "done" and (await job(db_session, "M1")).status == "done"
    for key in ("M3", "M4", "M5"):
        assert (await job(db_session, key)).status == "not_started", key
    assert await db_session.scalar(text("SELECT count(*) FROM contacts WHERE company_id = :c"), {"c": company}) == 2
    # Sunday noon Pacific is the latest it waits, the clocks having gone back that morning.
    await tick(db_session, when=datetime(2026, 11, 1, 19, 59))
    assert (await job(db_session, "M3")).status == "not_started"
    await tick(db_session, when=datetime(2026, 11, 1, 20, 0))
    assert (await job(db_session, "M3")).status != "not_started"


async def test_sheets_are_in_lets_the_dedupe_start_on_saturday_night(db_session):
    saturday_night = datetime(2026, 11, 1, 4, 30)
    admin = await confirmed(db_session, saturday_night)
    await db_session.commit()
    await tick(db_session, when=saturday_night)
    assert (await job(db_session, "M3")).status == "not_started"
    await service.sheets_are_in(db_session, admin, saturday_night)
    await tick(db_session, when=saturday_night)
    assert (await job(db_session, "M3")).status != "not_started"


async def test_a_late_sheet_replans_and_nobody_waits_for_a_sheet_they_arent_held_for(db_session):
    saturday = datetime(2026, 10, 31, 22, 0)
    admin = await confirmed(db_session, saturday)
    await service.sheets_are_in(db_session, admin, saturday)
    company, rep = await _rep_account(db_session, "Waiting Co")
    await db_session.commit()
    await tick(db_session, when=saturday)
    before = await plan_of(db_session, company)
    assert (await job(db_session, "M5")).status == "done" and (before.mode, before.status) == ("new", "planned")

    # A sheet arrives, and eligibility runs again for it.
    data = workbook({"S": [["Name", "Title", "Email", "Website"], ["Vee Pee", "VP Services", "vee@waiting-co.com", "waiting-co.com"]]})
    await upload(db_session, admin, rep, data, when=saturday)
    assert (await job(db_session, "M5")).status == "not_started"
    await tick(db_session, when=saturday)
    after = await plan_of(db_session, company)
    assert (after.mode, after.status, after.detail["contacts"]) == ("fill", "planned", 1)


async def test_what_prospecting_already_started_isnt_replanned(db_session):
    await confirmed(db_session)
    company, _ = await _rep_account(db_session, "Started Co")
    await db_session.commit()
    await tick(db_session)
    plan = await plan_of(db_session, company)
    plan.status = "running"
    (await job(db_session, "M5")).status = "not_started"
    await db_session.commit()
    await tick(db_session)
    assert (await plan_of(db_session, company)).status == "running"


# The tick


async def test_a_tick_does_nothing_before_the_snapshot_or_while_another_holds_the_lease(db_session):
    await _duplicates(db_session)
    assert "skipped" in await tick(db_session)
    await confirmed(db_session)
    state = await db_session.get(MigrationSettingsRecord, 1)
    state.tick_until = NOW + timedelta(minutes=5)
    await db_session.commit()
    assert "skipped" in await tick(db_session)
    state.tick_until = NOW - timedelta(minutes=1)
    await db_session.commit()
    assert (await tick(db_session))["M3"] == "done"
    assert (await db_session.get(MigrationSettingsRecord, 1, populate_existing=True)).tick_until is None


async def test_batches_list_newest_job_first_and_leave_out_empty_ones(db_session):
    admin = await confirmed(db_session)
    await _duplicates(db_session)
    await tick(db_session)
    keys = [batch.job_key for batch in (await service.overview(db_session, admin)).batches]
    assert keys == sorted(keys, key=lambda key: int(key[1:]), reverse=True) and "M3" in keys
    empty = await db_session.scalar(text("SELECT count(*) FROM migration_batch b WHERE NOT EXISTS (SELECT 1 FROM migration_change c WHERE c.batch_id = b.id)"))
    assert empty + len(keys) == await db_session.scalar(text("SELECT count(*) FROM migration_batch"))


async def test_eligibility_runs_again_when_resumed_after_an_undo(db_session):
    admin = await confirmed(db_session)
    await _rep_account(db_session, "Back Co")
    person_id = await make_prospect(db_session, (await db_session.scalar(text("SELECT id FROM companies WHERE name = 'Back Co'"))), first_name="Vee", title="VP Services")
    await db_session.commit()
    await tick(db_session)
    assert (await contact(db_session, person_id)).prospect_status == "ready"
    batch = await db_session.scalar(select(MigrationBatchRecord).where(MigrationBatchRecord.job_key == "M5"))
    await service.undo_batch(db_session, admin, batch.id, NOW)
    assert (await contact(db_session, person_id)).prospect_status is None and (await job(db_session, "M5")).status == "stopped"
    await service.resume(db_session, admin, "M5", NOW)
    await tick(db_session)
    assert (await contact(db_session, person_id)).prospect_status == "ready" and (await job(db_session, "M5")).status == "done"


async def test_the_page_says_how_many_sheets_each_rep_has_sent(db_session):
    admin = await confirmed(db_session)
    rep = await make_user(db_session, role="sdr", name="Sam")
    await upload(db_session, admin, rep, workbook({"S": [["Name", "Email"], ["Ada", "a@b.co"]]}))
    view = await service.overview(db_session, admin)
    assert next(item for item in view.reps if item.id == rep).sheets == 1


def test_journal_dates_round_trip_through_json():
    assert json.loads(json.dumps(date(2026, 1, 1), default=str)) == "2026-01-01"
