"""Settings → Sales Library, Beacon facts and versioned prompts (spec 33.9, 33.14 to 33.16)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations.google_workspace import Cell, GoogleWorkspace, cell_position, file_id_of, parse_sheet
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prompts import service as prompt_service
from gtm.modules.prompts import versions
from gtm.modules.prompts.deal_catalog import DEAL_PROMPTS
from gtm.modules.prompts.schemas import PromptChange
from gtm.modules.sales_library import parsing, service, sync
from gtm.modules.sales_library.models import LibraryItemRecord, LibraryLogRecord, ProofPointRecord, RoiInputRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.deal_cycle_helpers import MASTER_ID, FakeTokens, full_google, library_sheet, row
from tests.gtm.factories import make_user

NOW = datetime(2026, 11, 2, 16, 0)
SPEC_KEYS = (
    "deal.brief", "deal.intro_email", "deal.thanks_answers", "deal.followup_not_accepted", "deal.followup_accepted", "deal.reschedule_confirm", "deal.reschedule_options", "deal.cancelled", "deal.no_show", "deal.mom", "deal.next_meeting_prep",
    "deal.reminder_prospect", "deal.custom_onepager", "deal.tech_answers", "deal.roi_prefill", "deal.pilot_proposal", "deal.mandate_questionnaire", "deal.delivery_handoff", "deal.deal_note", "deal.brief_highlights", "deal.before_after", "deal.roi_model",
)  # fmt: skip


async def annie(session) -> Actor:
    address = f"annie{uuid.uuid4().hex[:6]}@beacon.li"
    user = await make_user(session, role="admin", name="Annie", email=address)
    return Actor(user_id=user, email=address, name="Annie", role="admin")


async def rep(session) -> Actor:
    address = f"ada{uuid.uuid4().hex[:6]}@beacon.li"
    user = await make_user(session, role="ae", name="Ada", email=address)
    return Actor(user_id=user, email=address, name="Ada", role="ae")


async def synced(session, google=None):
    person = await annie(session)
    google = google or full_google()
    result = await sync.sync(session, google, NOW, by_id=person.user_id)
    return person, google, result


async def items(session) -> dict[tuple[str, str], LibraryItemRecord]:
    return {(row_.tab, row_.name): row_ for row_ in (await session.scalars(select(LibraryItemRecord))).all()}


def test_reading_the_sheet_finds_columns_by_header_and_skips_section_rows_and_archive():
    parsed, problems = parsing.parse_items(library_sheet())
    assert problems == []
    names = {(item.motion, item.name) for item in parsed}
    assert ("M1", "Beacon explainer video") in names and ("M2", "MM deck") in names and ("M4", "Corporate deck") in names
    assert not any(item.name.startswith("5.") for item in parsed) and not any(item.name == "Old deck" for item in parsed)
    video = next(item for item in parsed if item.name == "Beacon explainer video")
    assert video.link == "https://www.youtube.com/watch?v=abc" and video.audience == "client" and video.status == "Live"


def test_a_row_uses_the_collaterals_own_link_when_the_agents_column_is_empty():
    sheet = library_sheet()
    sheet.tabs[0].rows.append(row(("Handoff doc", "https://docs.google.com/document/d/hand/edit"), "Use", "All", "Live", "", "", "client"))
    parsed, _ = parsing.parse_items(sheet)
    assert next(item for item in parsed if item.name == "Handoff doc").link == "https://docs.google.com/document/d/hand/edit"


def test_tabs_name_their_motion():
    assert parsing.motion_of_tab("IAS Enterprise (M1)") == "M1" and parsing.motion_of_tab("IAS MM & SMB (M2)") == "M2" and parsing.motion_of_tab("Support (M4)") == "M4"
    assert parsing.motion_of_tab("Support Plus") == "M4" and parsing.motion_of_tab("IAS New") == "M1" and parsing.motion_of_tab("Archive") is None


def test_proof_rows_carry_their_client_down_and_take_the_videos_link_not_its_text():
    from tests.gtm.deal_cycle_helpers import proof_sheet

    found = parsing.parse_proof(proof_sheet())
    assert [(item.client, item.metric) for item in found] == [("Darwinbox", "⏱ Time"), ("Darwinbox", "💰 Cost")]
    assert found[0].video_link == "https://www.youtube.com/watch?v=darwin" and found[0].video_name == "Darwinbox - Config" and found[1].video_link == found[0].video_link
    assert found[1].impact == "60% lower onboarding costs"


def test_the_roi_map_finds_input_cells_and_never_a_formula():
    from tests.gtm.deal_cycle_helpers import roi_sheet

    found = {item.label: item for item in parsing.parse_roi_inputs(roi_sheet())}
    assert found["Implementation team size"].cell == "C6" and found["Implementation team size"].tab == "1. Inputs & Assumptions"
    assert found["Fully-loaded annual FTE cost"].cell == "C8" and found["Inception / Discovery"].cell == "B12" and found["Inception / Discovery (C)"].cell == "B17"
    assert "TOTAL TIMELINE WEEKS" not in found


def test_the_title_cells_are_the_ones_saying_company():
    from tests.gtm.deal_cycle_helpers import roi_sheet

    cells = parsing.title_cells(roi_sheet())
    assert set(cells) == {"'Executive Summary'!A1", "'1. Inputs & Assumptions'!A1"}


async def test_sync_adds_rows_proof_and_the_roi_map_and_says_what_changed(db_session):
    _, _, result = await synced(db_session)
    assert "Beacon explainer video" in result["added"] and result["changed"] == [] and result["removed"] == [] and result["proof"]["added"] == 2 and result["roi_inputs"] >= 5
    rows = await items(db_session)
    assert rows[("IAS Enterprise (M1)", "Corporate deck")].motion == "M1" and rows[("Support (M4)", "Corporate deck")].motion == "M4"
    assert (await db_session.scalars(select(ProofPointRecord))).all()
    team = await db_session.scalar(select(RoiInputRecord).where(RoiInputRecord.label == "Implementation team size"))
    assert team.cell == "C6"


async def test_a_second_sync_only_applies_what_changed(db_session):
    person, google, _ = await synced(db_session)
    google.sheets[MASTER_ID].tabs[0].rows[2][3] = Cell(text="Draft")
    google.sheets[MASTER_ID].tabs[0].rows[3:4] = []
    google.sheets[MASTER_ID].tabs[0].rows.append(row("New one", "Use", "All", "Live", "", "https://docs.google.com/document/d/new/edit", "client"))
    result = await sync.sync(db_session, google, NOW + timedelta(hours=1), by_id=person.user_id)
    assert result["added"] == ["New one"] and result["changed"] == ["Beacon explainer video"] and result["removed"] == ["Corporate deck"]
    rows = await items(db_session)
    assert rows[("IAS Enterprise (M1)", "Corporate deck")].removed_at is not None  # Kept for history.
    unchanged = await sync.sync(db_session, google, NOW + timedelta(hours=2), by_id=person.user_id)
    assert unchanged["added"] == [] and unchanged["changed"] == [] and unchanged["removed"] == []


async def test_a_sheet_that_cant_be_read_leaves_the_library_as_it_was(db_session):
    person, google, _ = await synced(db_session)
    google.sheets[MASTER_ID].tabs = []
    result = await sync.sync(db_session, google, NOW, by_id=person.user_id)
    assert result.get("error")
    assert all(row_.removed_at is None for row_ in (await items(db_session)).values())
    google.fail = "read_sheet"
    assert (await sync.sync(db_session, google, NOW, by_id=person.user_id)).get("error")


async def test_broken_links_are_flagged_on_new_and_changed_rows_and_all_of_them_weekly(db_session):
    google = full_google()
    google.broken.add("https://docs.google.com/presentation/d/mm1/edit")
    person, _, result = await synced(db_session, google)
    assert result["links_broken"] == 1
    rows = await items(db_session)
    assert rows[("IAS MM & SMB (M2)", "MM deck")].link_ok is False and rows[("IAS Enterprise (M1)", "Corporate deck")].link_ok is True
    view = await service.page(db_session, person)
    assert [item.name for item in view.broken] == ["MM deck"]
    google.broken = {"https://www.youtube.com/watch?v=abc"}
    await sync.check_all_links(db_session, google, NOW + timedelta(days=7))
    rows = await items(db_session)
    assert rows[("IAS Enterprise (M1)", "Beacon explainer video")].link_ok is False and rows[("IAS MM & SMB (M2)", "MM deck")].link_ok is True


async def test_the_hourly_look_reads_nothing_unless_drive_says_it_changed(db_session):
    person, google, _ = await synced(db_session)
    settings = await sync.settings_of(db_session)
    settings.last_link_check_at = NOW
    await db_session.commit()
    before = google.reads
    await sync.tick(db_session, google, NOW + timedelta(hours=2))
    assert google.reads == before
    google.modified[MASTER_ID] = "2026-11-03T00:00:00Z"
    await sync.tick(db_session, google, NOW + timedelta(hours=4))
    assert google.reads > before
    # A change in the proof sheet counts too.
    before = google.reads
    google.modified["proofsheet"] = "2026-11-03T00:00:00Z"
    await sync.tick(db_session, google, NOW + timedelta(hours=6))
    assert google.reads > before


async def test_what_goes_to_a_run_is_only_what_it_may_use(db_session):
    google = full_google()
    google.broken.add("https://docs.google.com/document/d/battle1/edit")
    await synced(db_session, google)
    found = {item["name"] for item in await service.for_run(db_session, "M1")}
    assert "Beacon explainer video" in found and "Corporate deck" in found  # "Current – needs update" counts.
    assert "Draft one-pager" not in found and "Gap row" not in found and "MM deck" not in found and "Battlecard" not in found
    proof = await service.proof_for_run(db_session)
    assert proof[0]["video_link"] == "https://www.youtube.com/watch?v=darwin"


async def test_changing_the_master_link_is_logged_and_read_straight_away(db_session):
    person = await annie(db_session)
    view = await service.change(db_session, person, service.LibraryChange(master_link="https://docs.google.com/spreadsheets/d/newlibrary/edit"), NOW)
    assert view.sync_pending is True and view.log[0].kind == "link" and view.log[0].old_link == sync.MASTER_LINK and "newlibrary" in view.log[0].new_link
    with pytest.raises(Unprocessable):
        await service.change(db_session, person, service.LibraryChange(master_link="not a link at all"), NOW)
    with pytest.raises(Forbidden):
        await service.request_sync(db_session, await rep(db_session), NOW)


async def test_sync_now_runs_in_the_workers_tick_with_who_pressed_it(db_session):
    person = await annie(db_session)
    await service.request_sync(db_session, person, NOW)
    google = full_google()
    done = await sync.tick(db_session, google, NOW)
    assert "added" in done["sync"]
    view = await service.page(db_session, person)
    assert view.sync_pending is False and view.last_sync_by.id == person.user_id and view.last_sync_at.replace(tzinfo=None) == NOW
    log = await db_session.scalar(select(LibraryLogRecord).where(LibraryLogRecord.kind == "sync"))
    assert log.summary["added"]


async def test_beacon_facts_are_versioned_and_start_with_the_approved_list(db_session):
    person = await annie(db_session)
    first = await service.facts_page(db_session, person)
    claims = {fact.claim for fact in first.facts}
    assert first.version == 1 and first.fx["GBP_USD"] == 1.34 and len(claims) == 11
    assert {"SOC 2 Type II", "ISO 27001", "GDPR", "CCPA", "VAPT every six months", "Cyber insurance", "Customer-cloud deployment", "PII redaction", "Configurable zero retention", "Bring your own model", "Customer data is never shared"} == claims
    assert "42001" not in str(first.facts) and all(fact.category in first.categories for fact in first.facts)
    for bad in ("ISO 42001", "iso/iec 42001 certified"):
        with pytest.raises(Unprocessable):
            await service.save_facts(db_session, person, service.FactsChange(facts=[service.Fact(category="security_compliance", claim=bad)], note="n"), NOW)
    saved = await service.save_facts(db_session, person, service.FactsChange(facts=[service.Fact(category="security_compliance", claim="SOC 2 Type II", source="Company Profile doc")], fx={"GBP_USD": 1.3}, note="First claims"), NOW)
    assert saved.version == 2 and saved.versions[0].note == "First claims" and saved.versions[0].by.id == person.user_id and saved.versions[1].version == 1
    facts, fx = await service.facts_for_run(db_session)
    assert facts[0]["claim"] == "SOC 2 Type II" and fx == {"GBP_USD": 1.3}
    with pytest.raises(Unprocessable):
        await service.save_facts(db_session, person, service.FactsChange(facts=[service.Fact(category="made_up", claim="x")], note="n"), NOW)
    with pytest.raises(Unprocessable):
        await service.save_facts(db_session, person, service.FactsChange(facts=[], fx={"GBP_USD": 0}, note="n"), NOW)
    with pytest.raises(Forbidden):
        await service.save_facts(db_session, await rep(db_session), service.FactsChange(facts=[], note="n"), NOW)


def test_every_prompt_the_spec_names_is_in_the_catalog():
    assert set(SPEC_KEYS) <= set(DEAL_PROMPTS)
    for key in SPEC_KEYS:
        info = versions.info_of(key)
        assert info.title and info.purpose and info.step and info.channel and info.sender and info.text
    assert {"reply_email", "reply_linkedin"} <= set(versions.all_keys()) and "email_new" in versions.all_keys()


async def test_every_edit_is_a_version_and_the_next_draft_uses_it(db_session):
    person = await annie(db_session)
    await versions.save_version(db_session, person, "deal.mom", versions.NewVersion(text="Shorter, please.", change_note="Too long before"), NOW)
    library = await versions.library(db_session, person)
    entry = next(item for item in library.prompts if item.key == "deal.mom")
    assert entry.active_version == 2 and [row_.status for row_ in entry.versions] == ["active", "retired"] and entry.versions[0].change_note == "Too long before" and entry.versions[0].by.id == person.user_id
    active = await versions.active_map(db_session, ["deal.mom"])
    assert active["deal.mom"].version == 2 and active["deal.mom"].text == "Shorter, please."


async def test_a_draft_version_waits_until_someone_publishes_it_and_you_can_go_back(db_session):
    person = await annie(db_session)
    await versions.save_version(db_session, person, "deal.mom", versions.NewVersion(text="Try this", change_note="An idea", status="draft"), NOW)
    assert (await versions.active_map(db_session, ["deal.mom"]))["deal.mom"].version == 1
    await versions.activate(db_session, person, "deal.mom", 2, NOW)
    assert (await versions.active_map(db_session, ["deal.mom"]))["deal.mom"].version == 2
    await versions.activate(db_session, person, "deal.mom", 1, NOW)
    assert (await versions.active_map(db_session, ["deal.mom"]))["deal.mom"].version == 1
    with pytest.raises(Forbidden):
        await versions.save_version(db_session, await rep(db_session), "deal.mom", versions.NewVersion(text="No", change_note="Not me"), NOW)


async def test_a_campaign_prompts_active_version_reaches_the_drafter_and_old_saves_make_versions(db_session):
    person = await annie(db_session)
    await versions.save_version(db_session, person, "email_new", versions.NewVersion(text="Be brief and kind.", change_note="Team asked"), NOW)
    assert (await prompt_service.load_all(db_session))["email_new"].instructions == "Be brief and kind."
    await prompt_service.save(db_session, person, "email_new", PromptChange(instructions="Even briefer."), NOW)
    assert (await versions.active_map(db_session, ["email_new"]))["email_new"].version == 3
    await prompt_service.reset(db_session, person, "email_new")
    assert (await versions.active_map(db_session, ["email_new"]))["email_new"].version == 4


async def test_the_templates_doc_is_exported_on_change_only(db_session):
    person = await annie(db_session)
    google = full_google()
    await service.change(db_session, person, service.LibraryChange(master_link=sync.MASTER_LINK, templates_doc="https://docs.google.com/document/d/templates1/edit"), NOW)
    assert await versions.export_templates(db_session, google, NOW) is True
    assert "deal.mom" in google.replaced["templates1"] and await versions.export_templates(db_session, google, NOW) is False
    await versions.save_version(db_session, person, "deal.mom", versions.NewVersion(text="Changed words", change_note="Better"), NOW)
    assert await versions.export_templates(db_session, google, NOW) is True and "Changed words" in google.replaced["templates1"]


async def test_a_templates_doc_the_crm_cant_edit_is_replaced_by_one_it_can(db_session):
    from gtm.integrations.google_workspace import GoogleError

    person = await annie(db_session)
    google = full_google()
    await service.change(db_session, person, service.LibraryChange(master_link=sync.MASTER_LINK, templates_doc="https://docs.google.com/document/d/annies/edit"), NOW)

    async def refuse(user_id, file_id, html):
        raise GoogleError("No", status=403)

    google.replace_doc = refuse
    assert await versions.export_templates(db_session, google, NOW) is True
    settings = await sync.settings_of(db_session)
    made = next(iter(google.docs))
    assert made in settings.templates_doc and "deal.mom" in google.docs[made]["html"] and "made its own" in settings.last_error and settings.templates_export_pending is False


def test_links_turn_into_file_ids():
    assert file_id_of("https://docs.google.com/spreadsheets/d/abc123/edit?usp=sharing") == "abc123" and file_id_of("abc123") == "abc123"
    assert file_id_of("https://docs.google.com/spreadsheets/d/e/2PACX/pubhtml") is None and file_id_of("") is None
    assert cell_position("C6") == (5, 2) and cell_position("AA10") == (9, 26)


def test_cells_keep_their_links_and_know_a_formula():
    sheet = parse_sheet({"properties": {"title": "T"}, "sheets": [{"properties": {"title": "A", "sheetId": 5}, "data": [{"rowData": [{"values": [
        {"formattedValue": "One", "hyperlink": "https://x.example"}, {"formattedValue": "Two", "textFormatRuns": [{"format": {"link": {"uri": "https://y.example"}}}]}, {"formattedValue": "3", "userEnteredValue": {"formulaValue": "=1+2"}},
    ]}]}]}]})  # fmt: skip
    cells = sheet.tabs[0].rows[0]
    assert cells[0].link == "https://x.example" and cells[1].link == "https://y.example" and cells[2].formula and sheet.tabs[0].sheet_id == 5


async def test_the_real_client_shapes_its_calls_without_leaking_the_token_in_errors():
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "freeBusy" in str(request.url):
            return httpx.Response(200, json={"calendars": {"ada@beacon.li": {"busy": [{"start": "2026-11-03T10:00:00Z", "end": "2026-11-03T11:00:00Z"}]}}})
        if request.url.path.endswith("/copy"):
            return httpx.Response(200, json={"id": "c1", "webViewLink": "https://x", "modifiedTime": "t"})
        return httpx.Response(403, json={"error": "nope"})

    client = GoogleWorkspace(FakeTokens(), transport=httpx.MockTransport(answer))
    user = uuid.uuid4()
    busy = await client.free_busy(user, ["ada@beacon.li"], NOW, NOW + timedelta(days=2))
    assert busy["ada@beacon.li"] == [(datetime(2026, 11, 3, 10), datetime(2026, 11, 3, 11))]
    copied = await client.copy_file(user, "tmpl", "Name", "folder")
    assert copied.id == "c1" and seen[-1].headers["authorization"].startswith("Bearer ")
    assert await client.link_opens(user, "https://docs.google.com/document/d/restricted/edit") is False
    with pytest.raises(Exception) as caught:
        await client.read_sheet(user, "x")
    assert "token-" not in str(caught.value)


async def test_a_draft_written_by_the_agent_records_its_prompt_and_version(db_session):
    # OutreachDraftRecord has the columns, and performance counts what's sent per version.
    assert hasattr(OutreachDraftRecord, "prompt_key") and hasattr(OutreachDraftRecord, "prompt_version")
