"""The Data room for Partnerships: who sees which item, the Partnerships Drive folder, and Sales staying as it was."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import select, text

from gtm.integrations.google_workspace import DriveEntry, GoogleError
from gtm.modules.library.models import LibraryItemRecord
from gtm.modules.library.scope import side_of
from gtm.modules.sales_library import partner_folder, service, sync
from gtm.modules.sales_library.service import PartnerFolderChange
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.deal_cycle_helpers import FakeWorkspace
from tests.gtm.factories import bearer, insert_row, make_user, token_for

NOW = dt.datetime(2026, 11, 14, 12, 0)
FOLDER = "https://drive.google.com/drive/folders/1PartnersFolderXYZ"
PARTNER = {workspace.HEADER: "partner"}
DOC = "https://docs.google.com/document/d/1{}DocDocDoc/edit"


async def _item(session, title, **columns) -> uuid.UUID:
    return await insert_row(session, "data_room_items", category=columns.pop("category", "decks"), title=title, embed_url=DOC.format(title[:3].ljust(3, "x")),
                            created_at=NOW, updated_at=NOW, **columns)  # fmt: skip


async def _people(session):
    """A Partnerships rep (has the capability) and a Sales rep."""
    pat = await make_user(session, role="ae", name="Pat Partner")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": pat})
    sal = await make_user(session, role="ae", name="Sal Sales")
    return token_for(pat, "ae"), token_for(sal, "ae")


def _titles(response) -> list[str]:
    return [item["title"] for item in response.json()["items"]]


class Folder(FakeWorkspace):
    def __init__(self, entries: list[DriveEntry]) -> None:
        super().__init__()
        self.entries, self.fails = entries, False

    async def list_folder(self, user_id, folder_id):
        if self.fails:
            raise GoogleError("Google refused listing a folder (404).", status=404)
        return list(self.entries)


def entry(file_id, path, mime="application/pdf"):
    return DriveEntry(id=file_id, name=path.split("/")[-1], mime=mime, path=path)


async def _settings(session, link=FOLDER):
    settings = await sync.settings_of(session)
    settings.partner_folder_link, settings.partner_folder_reader_id = link, await make_user(session, role="admin", name="Annie")
    await session.flush()
    return settings


async def _drive_items(session):
    return {row.title: row for row in (await session.scalars(select(LibraryItemRecord).where(LibraryItemRecord.source == "drive"))).all()}


def test_a_motion_decides_the_side_and_without_one_the_choice_does():
    assert [side_of(m, None) for m in ("M1", "M2", "M3", "M4", "M5")] == ["sales", "sales", "partner", "sales", "partner"]
    assert side_of("M3", "shared") == "partner" and side_of(None, "shared") == "shared" and side_of(None, None) == "sales" and side_of(None, "nonsense") == "sales"


async def test_sales_sees_exactly_what_it_saw_before_and_never_a_partner_item(api, db_session):
    pat, sal = await _people(db_session)
    await _item(db_session, "Old deck")  # as every existing item is: no scope given, so the column default applies
    await _item(db_session, "Partner deck", scope="partner")
    await _item(db_session, "Both deck", scope="shared")
    await _item(db_session, "Dropped deck", scope="sales", removed_at=NOW)

    sales = await api.get("/api/v2/library", headers=bearer(sal))
    partner = await api.get("/api/v2/library", headers={**bearer(pat), **PARTNER})

    assert sorted(_titles(sales)) == ["Both deck", "Old deck"] and sorted(_titles(partner)) == ["Both deck", "Partner deck"]
    old = next(i for i in sales.json()["items"] if i["title"] == "Old deck")
    assert (old["scope"], old["motion"], old["from_drive"]) == ("sales", None, False)
    # A Sales read with the header spelled for Sales is the same as none.
    assert sorted(_titles(await api.get("/api/v2/library", headers={**bearer(pat), workspace.HEADER: "sales"}))) == ["Both deck", "Old deck"]


async def test_the_existing_items_default_to_sales_only(db_session):
    await _item(db_session, "Any old item")
    assert (await db_session.scalar(text("SELECT scope FROM data_room_items WHERE title = 'Any old item'"))) == "sales"


async def test_a_person_without_the_partner_capability_cannot_open_the_partner_page(api, db_session):
    _, sal = await _people(db_session)
    assert (await api.get("/api/v2/library", headers={**bearer(sal), **PARTNER})).status_code == 403


async def test_search_and_the_assistants_read_keep_to_the_workspace(api, db_session):
    from gtm.modules.library import service as library

    await _item(db_session, "Pricing sheet", scope="sales")
    await _item(db_session, "Partner pricing", scope="partner")
    await _item(db_session, "Shared pricing", scope="shared")
    try:
        workspace.scope(db_session, "partner")
        assert sorted(i.title for i in await library.search(db_session, query="pricing", stage=None, for_customer=False, limit=10)) == ["Partner pricing", "Shared pricing"]
        workspace.scope(db_session, "sales")
        assert sorted(i.title for i in await library.search(db_session, query="pricing", stage=None, for_customer=False, limit=10)) == ["Pricing sheet", "Shared pricing"]
    finally:
        workspace.scope(db_session, "sales")


async def _admin(session):
    admin = await make_user(session, role="admin", name="Ann Admin")
    return token_for(admin, "admin")


async def test_a_new_item_starts_on_the_side_it_is_added_from_and_a_motion_overrides(api, db_session):
    _pat, sal = await _people(db_session)
    adm = await _admin(db_session)
    body = {"title": "Channel deck", "url": "https://docs.google.com/presentation/d/1ChannelDeck1/edit", "category": "decks"}
    from_partner = (await api.post("/api/v2/library/items", json=body, headers={**bearer(adm), **PARTNER})).json()
    from_sales = (await api.post("/api/v2/library/items", json={**body, "title": "Sales deck"}, headers=bearer(sal))).json()
    shared = (await api.post("/api/v2/library/items", json={**body, "title": "Common", "scope": "shared"}, headers=bearer(sal))).json()
    motion = await api.post("/api/v2/library/items", json={**body, "title": "M5 deck", "scope": "shared", "motion": "M5"}, headers=bearer(adm))
    assert (from_partner["scope"], from_sales["scope"], shared["scope"], motion.json()["scope"]) == ("partner", "sales", "shared", "partner")
    assert (await api.post("/api/v2/library/items", json={**body, "motion": "M9"}, headers=bearer(sal))).status_code == 422

    # Editing: clearing the motion keeps the side; picking Both shares it; a motion moves it (a Partnerships motion is an admin's call).
    item = from_sales["id"]
    assert (await api.patch(f"/api/v2/library/items/{item}", json={"scope": "shared"}, headers=bearer(sal))).json()["scope"] == "shared"
    assert (await api.patch(f"/api/v2/library/items/{item}", json={"motion": "M3"}, headers=bearer(adm))).json()["scope"] == "partner"


async def test_in_partnerships_only_admins_add_edit_pin_or_remove_items_and_anyone_still_opens_them(api, db_session):
    pat, sal = await _people(db_session)
    adm = await _admin(db_session)
    partner_item = await _item(db_session, "Partner deck", scope="partner")
    shared_item = await _item(db_session, "Both deck", scope="shared")
    body = {"title": "Channel deck", "url": "https://docs.google.com/presentation/d/1ChannelDeck1/edit", "category": "decks"}
    as_partner, as_admin = {**bearer(pat), **PARTNER}, {**bearer(adm), **PARTNER}

    # A partner user who is not an admin: every write is refused, and nothing changed.
    assert (await api.post("/api/v2/library/items", json=body, headers=as_partner)).status_code == 403
    for item in (partner_item, shared_item):
        assert (await api.patch(f"/api/v2/library/items/{item}", json={"pinned": True}, headers=as_partner)).status_code == 403
        assert (await api.patch(f"/api/v2/library/items/{item}", json={"title": "Renamed"}, headers=as_partner)).status_code == 403
        assert (await api.delete(f"/api/v2/library/items/{item}", headers=as_partner)).status_code == 403
        assert (await api.post(f"/api/v2/library/items/{item}/used", headers=as_partner)).status_code == 204
    assert sorted(_titles(await api.get("/api/v2/library", headers=as_partner))) == ["Both deck", "Partner deck"]

    # The same non-admin cannot send an item to Partnerships from the Sales side either.
    assert (await api.post("/api/v2/library/items", json={**body, "scope": "partner"}, headers=bearer(sal))).status_code == 403
    assert (await api.post("/api/v2/library/items", json={**body, "motion": "M3"}, headers=bearer(sal))).status_code == 403

    # An admin can do all of it, in Partnerships.
    made = await api.post("/api/v2/library/items", json=body, headers=as_admin)
    assert made.status_code == 201 and made.json()["scope"] == "partner"
    assert (await api.patch(f"/api/v2/library/items/{partner_item}", json={"pinned": True}, headers=as_admin)).status_code == 200
    assert (await api.patch(f"/api/v2/library/items/{shared_item}", json={"title": "Renamed"}, headers=as_admin)).status_code == 200
    assert (await api.delete(f"/api/v2/library/items/{partner_item}", headers=as_admin)).status_code == 204


async def test_sales_users_still_add_edit_and_remove_sales_and_shared_items_exactly_as_before(api, db_session):
    _pat, sal = await _people(db_session)
    sales_item, shared_item = await _item(db_session, "Sales deck"), await _item(db_session, "Both deck", scope="shared")
    body = {"title": "New deck", "url": "https://docs.google.com/presentation/d/1ChannelDeck1/edit", "category": "decks"}
    made = await api.post("/api/v2/library/items", json=body, headers=bearer(sal))
    assert made.status_code == 201 and made.json()["scope"] == "sales"
    assert (await api.post("/api/v2/library/items", json={**body, "title": "Both", "scope": "shared"}, headers=bearer(sal))).status_code == 201
    for item in (sales_item, shared_item):
        assert (await api.patch(f"/api/v2/library/items/{item}", json={"pinned": True}, headers=bearer(sal))).status_code == 200
    assert (await api.delete(f"/api/v2/library/items/{sales_item}", headers=bearer(sal))).status_code == 204
    assert (await api.delete(f"/api/v2/library/items/{shared_item}", headers=bearer(sal))).status_code == 204


async def test_an_item_of_the_other_workspace_cannot_be_opened_edited_or_removed(api, db_session):
    pat, sal = await _people(db_session)
    mine, theirs = await _item(db_session, "Sales only"), await _item(db_session, "Partner only", scope="partner")
    partner_side, sales_side = {**bearer(pat), **PARTNER}, bearer(sal)

    assert [(await api.post(f"/api/v2/library/items/{mine}/used", headers=partner_side)).status_code, (await api.post(f"/api/v2/library/items/{theirs}/used", headers=sales_side)).status_code] == [404, 404]
    assert [(await api.patch(f"/api/v2/library/items/{mine}", json={"pinned": True}, headers=partner_side)).status_code, (await api.patch(f"/api/v2/library/items/{theirs}", json={"pinned": True}, headers=sales_side)).status_code] == [404, 404]
    assert [(await api.delete(f"/api/v2/library/items/{mine}", headers=partner_side)).status_code, (await api.delete(f"/api/v2/library/items/{theirs}", headers=sales_side)).status_code] == [404, 404]
    assert (await api.post(f"/api/v2/library/items/{theirs}/used", headers=partner_side)).status_code == 204
    assert (await api.delete(f"/api/v2/library/items/{mine}", headers=sales_side)).status_code == 204


async def test_the_folder_setting_starts_blank_and_an_admin_sets_and_clears_it(db_session):
    admin = Actor(user_id=await make_user(db_session, role="admin", name="Annie"), email="annie@beacon.li", name="Annie", role="admin")
    rep = Actor(user_id=await make_user(db_session, role="ae", name="Ada"), email="ada@beacon.li", name="Ada", role="ae")
    blank = await service.page(db_session, admin)
    assert blank.partner_folder.link is None and blank.partner_folder.items == 0 and not blank.partner_folder.sync_pending

    with pytest.raises(Forbidden):
        await service.change_partner_folder(db_session, rep, PartnerFolderChange(link=FOLDER), NOW)
    # Annie-style editors (the sequences or Sales sourcing capability) change Sales' settings, but not the Partnerships folder: admins only.
    editor = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role="ae", capabilities=frozenset(service.EDITOR_CAPABILITIES))
    assert service.can_edit(editor)
    with pytest.raises(Forbidden):
        await service.change_partner_folder(db_session, editor, PartnerFolderChange(link=FOLDER), NOW)
    with pytest.raises(Forbidden):
        await service.request_partner_folder_sync(db_session, editor, NOW)
    with pytest.raises(Unprocessable):
        await service.change_partner_folder(db_session, admin, PartnerFolderChange(link="https://example.com/nothing"), NOW)
    with pytest.raises(Unprocessable):
        await service.request_partner_folder_sync(db_session, admin, NOW)

    set_ = (await service.change_partner_folder(db_session, admin, PartnerFolderChange(link=FOLDER), NOW)).partner_folder
    assert set_.link == FOLDER and set_.sync_pending and set_.reader.name == "Annie"
    cleared = (await service.change_partner_folder(db_session, admin, PartnerFolderChange(link=" "), NOW)).partner_folder
    assert cleared.link is None and not cleared.sync_pending and cleared.reader is None


async def test_with_no_folder_set_the_worker_makes_nothing_and_calls_nothing(db_session):
    google = Folder([entry("f1", "Decks/Deck.pdf")])
    google.entries.append(entry("f2", "x.pdf"))
    await sync.settings_of(db_session)
    assert "partner_folder" not in await sync.tick(db_session, google, NOW)
    assert await _drive_items(db_session) == {}


async def test_the_folder_sync_makes_partner_items_filed_by_subfolder_and_motion(db_session):
    google = Folder([
        entry("f1", "Decks/Channel deck.pdf"), entry("f2", "Videos/M3 launch/Demo.mp4", "video/mp4"), entry("f3", "Notes.pdf"),
        entry("f4", "Stuff/M1 only/odd.pdf"), entry("f5", "Playbook", "application/vnd.google-apps.document"),
    ])  # fmt: skip
    settings = await _settings(db_session)
    result = await partner_folder.sync_folder(db_session, google, settings, NOW)
    items = await _drive_items(db_session)

    assert sorted(result["added"]) == sorted(items) and len(items) == 5 and settings.partner_folder_error is None and settings.partner_folder_summary["files"] == 5
    assert all(row.scope == "partner" and row.source == "drive" and not row.internal for row in items.values())
    assert (items["Channel deck.pdf"].category, items["Demo.mp4"].category, items["Notes.pdf"].category, items["Playbook"].category) == ("decks", "videos", "documentation", "documentation")
    assert items["Demo.mp4"].motion == "M3" and items["odd.pdf"].motion is None
    assert items["Playbook"].url == "https://docs.google.com/document/d/f5/edit" and items["Notes.pdf"].url == "https://drive.google.com/file/d/f3/view"


async def test_a_second_sync_keeps_what_people_set_follows_drive_titles_and_hides_gone_files(db_session):
    google = Folder([entry("f1", "Decks/Deck.pdf"), entry("f2", "Decks/Old.pdf")])
    settings = await _settings(db_session)
    await partner_folder.sync_folder(db_session, google, settings, NOW)
    items = await _drive_items(db_session)
    hand = await _item(db_session, "Pasted by hand", scope="partner")
    items["Deck.pdf"].pinned, items["Deck.pdf"].description, items["Deck.pdf"].category, items["Deck.pdf"].scope = True, "Use in intros", "videos", "shared"
    await db_session.flush()

    google.entries = [entry("f1", "Decks/Deck v2.pdf")]
    result = await partner_folder.sync_folder(db_session, google, settings, NOW + dt.timedelta(hours=1))
    await db_session.flush()
    row = await db_session.get(LibraryItemRecord, items["Deck.pdf"].id)

    assert result["changed"] == ["Deck v2.pdf"] and result["removed"] == ["Old.pdf"] and result["added"] == []
    assert (row.title, row.pinned, row.description, row.category, row.scope) == ("Deck v2.pdf", True, "Use in intros", "videos", "shared")
    assert (await db_session.get(LibraryItemRecord, items["Old.pdf"].id)).removed_at is not None and (await db_session.get(LibraryItemRecord, hand)).removed_at is None

    google.entries = [entry("f1", "Decks/Deck v2.pdf"), entry("f2", "Decks/Old.pdf")]
    back = await partner_folder.sync_folder(db_session, google, settings, NOW + dt.timedelta(hours=2))
    assert back["changed"] == ["Old.pdf"] and (await db_session.get(LibraryItemRecord, items["Old.pdf"].id)).removed_at is None


async def test_a_folder_that_cant_be_read_or_looks_empty_hides_nothing(db_session):
    google = Folder([entry("f1", "Decks/Deck.pdf")])
    settings = await _settings(db_session)
    await partner_folder.sync_folder(db_session, google, settings, NOW)

    google.fails = True
    assert "error" in await partner_folder.sync_folder(db_session, google, settings, NOW) and "wouldn't open" in settings.partner_folder_error
    google.fails, google.entries = False, []
    assert "error" in await partner_folder.sync_folder(db_session, google, settings, NOW) and "empty" in settings.partner_folder_error
    assert (await _drive_items(db_session))["Deck.pdf"].removed_at is None


async def test_the_workers_tick_reads_the_folder_on_request_then_hourly(db_session):
    google = Folder([entry("f1", "Decks/Deck.pdf")])
    settings = await _settings(db_session)
    settings.partner_folder_sync_requested_at = NOW
    await db_session.flush()
    first = await sync.tick(db_session, google, NOW)
    assert first["partner_folder"]["added"] == ["Deck.pdf"] and settings.partner_folder_sync_requested_at is None

    google.entries.append(entry("f2", "Decks/Two.pdf"))
    assert "partner_folder" not in await sync.tick(db_session, google, NOW + dt.timedelta(minutes=30))
    assert (await sync.tick(db_session, google, NOW + dt.timedelta(minutes=61)))["partner_folder"]["added"] == ["Two.pdf"]


async def test_the_folders_items_show_for_partners_only_and_not_in_the_sales_knowledge_read(api, db_session):
    pat, sal = await _people(db_session)
    await partner_folder.sync_folder(db_session, Folder([entry("f1", "Decks/Deck.pdf")]), await _settings(db_session), NOW)
    await _item(db_session, "Sales deck")
    await db_session.commit()

    assert _titles(await api.get("/api/v2/library", headers={**bearer(pat), **PARTNER})) == ["Deck.pdf"]
    assert _titles(await api.get("/api/v2/library", headers=bearer(sal))) == ["Sales deck"]

    from app.services import data_room_knowledge as read
    from gtm.modules.knowledge.models import SourceRecord

    await read.read_data_room(db_session)  # nobody has Google connected here: each item it reads leaves a "can't read" source
    sources = (await db_session.scalars(select(SourceRecord.title).where(SourceRecord.origin == "dataroom"))).all()
    assert sources == ["Sales deck"]
