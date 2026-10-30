"""The Data room, read for Zippy: each sheet's rows become assets, the files they link to are read, and search finds what's
inside them. Google is faked; the CRM's own code (the reader, team knowledge, search) is real."""
from __future__ import annotations

import json
from datetime import datetime

from app.clients import data_room_google as google
from app.clients.google_drive import KnowledgeFile
from app.services import data_room_knowledge as reader
from tests.gtm.factories import bearer, insert_row, make_user, token_for

DECK = "https://docs.google.com/presentation/d/PRESENTATION1234567890abcd/edit"
DOC = "https://docs.google.com/document/d/DOCUMENT1234567890abcdefgh/edit"
VIDEO = "https://www.youtube.com/watch?v=darwinbox"
PUBLISHED = "https://docs.google.com/spreadsheets/d/e/2PACX-1vTVpFWqmCtI/pubhtml"
FILES = {
    "PRESENTATION1234567890abcd": ("Implementation Studio overview", "application/vnd.google-apps.presentation",
                                   b"Implementation Studio configures the customer's HCM tenant from the SOW and cuts go-live time by 60%."),
    "DOCUMENT1234567890abcdefgh": ("Security overview", "application/vnd.google-apps.document",
                                   b"# Security\nBeacon is SOC 2 Type II certified and works inside the customer's guardrails."),
}


class FakeGoogle:
    def __init__(self, monkeypatch) -> None:
        self.rows = [
            [google.Cell("Name"), google.Cell("Stage"), google.Cell("Link")],
            [google.Cell("Implementation Studio overview deck"), google.Cell("Demo Done"), google.Cell("Open", [DECK])],
            [google.Cell("Darwinbox customer story"), google.Cell("POC"), google.Cell(VIDEO)],
        ]
        self.sheets = {"Decks and Collaterals": "SHEETID1234567890abcdefgh"}
        self.downloads: list[str] = []

        async def find(*, name, token_data, **_):
            sheet = self.sheets.get(name)
            return google.Found(status=0 if sheet else 404, updated_token=token_data, files=[{"id": sheet}] if sheet else [])

        async def read(*, file_id, token_data, **_):
            return google.SheetRead(status=0, updated_token=token_data, title="Decks", tabs=[google.SheetTab("Decks", self.rows)])

        async def meta(*, file_id, token_data, **_):
            name, mime, data = FILES[file_id]
            return google.FileMeta(status=0, updated_token=token_data, name=name, mime_type=mime, size=len(data))

        async def fetch(*, file_id, token_data, known_modified=None, **_):
            name, _mime, data = FILES[file_id]
            modified = "2026-10-20T10:00:00.000Z"
            if known_modified == modified:
                return KnowledgeFile(status=0, updated_token=token_data, name=name, modified_time=modified, mime_type="text/plain")
            self.downloads.append(file_id)
            return KnowledgeFile(status=0, updated_token=token_data, name=name, modified_time=modified, mime_type="text/plain", data=data)

        monkeypatch.setattr(reader.google, "find_sheets_named", find)
        monkeypatch.setattr(reader.google, "read_sheet", read)
        monkeypatch.setattr(reader.google, "file_meta", meta)
        monkeypatch.setattr(reader, "fetch_knowledge_file", fetch)


async def _setup(db) -> tuple[object, str]:
    admin = await make_user(db, role="admin", name="Annie", email="annie@beacon.test")
    now = datetime.utcnow()
    await insert_row(db, "user_email_connections", user_id=admin, email_address="annie@beacon.test", is_active=True, connected_at=now, updated_at=now,
                     token_data=json.dumps({"token": "t", "scopes": ["https://www.googleapis.com/auth/drive.readonly"]}))  # fmt: skip
    await insert_row(db, "data_room_items", category="decks", title="Decks and Collaterals", embed_url=PUBLISHED, created_at=now, updated_at=now)
    await insert_row(db, "data_room_items", category="documentation", title="Security overview", embed_url=DOC, description="SOC 2 and data handling",
                     created_at=now, updated_at=now)  # fmt: skip
    return admin, token_for(admin, "admin")


async def test_zippy_reads_whats_inside_the_data_room_and_links_the_asset(api, db_session, monkeypatch):
    fake = FakeGoogle(monkeypatch)
    admin, token = await _setup(db_session)

    counts = await reader.read_data_room(db_session, user_id=admin)
    assert (counts["assets"], counts["files_read"], counts["new"], counts["problems"]) == (3, 2, 3, 0)

    hits = (await api.get("/api/v2/knowledge/search?q=go-live%20time", headers=bearer(token))).json()
    assert hits and hits[0]["title"] == "Implementation Studio overview deck" and hits[0]["url"] == DECK and "60%" in hits[0]["text"]
    video = (await api.get("/api/v2/knowledge/search?q=Darwinbox%20customer%20story", headers=bearer(token))).json()
    assert video[0]["url"] == VIDEO
    security = (await api.get("/api/v2/knowledge/search?q=SOC%202", headers=bearer(token))).json()
    assert security[0]["title"] == "Security overview" and security[0]["url"] == DOC

    status = (await api.get("/api/v2/knowledge/data-room", headers=bearer(token))).json()
    assert (status["assets"], status["files_read"], status["problems"]) == (3, 2, []) and status["words"] > 20
    # Settings → Team knowledge lists what people added, not the Data room's files.
    listed = (await api.get("/api/v2/knowledge/sources", headers=bearer(token))).json()["items"]
    assert not [s for s in listed if s["origin"] == "dataroom"]

    # Unchanged files aren't downloaded again; a row that's gone is removed.
    fake.downloads.clear()
    fake.rows.pop()
    again = await reader.read_data_room(db_session, user_id=admin)
    assert fake.downloads == [] and again["removed"] == 1 and again["assets"] == 2
    left = (await api.get("/api/v2/knowledge/search?q=Darwinbox%20customer%20story", headers=bearer(token))).json()
    assert VIDEO not in [hit["url"] for hit in left]


async def test_a_sheet_zippy_cant_find_says_why_and_keeps_what_it_read_before(api, db_session, monkeypatch):
    fake = FakeGoogle(monkeypatch)
    admin, token = await _setup(db_session)
    await reader.read_data_room(db_session, user_id=admin)

    fake.sheets.clear()  # renamed in Drive, say
    counts = await reader.read_data_room(db_session, user_id=admin)
    assert counts["problems"] == 1
    status = (await api.get("/api/v2/knowledge/data-room", headers=bearer(token))).json()
    assert status["assets"] == 3 and "published" in status["problems"][0]["error"] and "annie@beacon.test" in status["problems"][0]["error"]


async def test_reading_the_data_room_needs_someone_with_drive_connected(api, db_session):
    now = datetime.utcnow()
    await insert_row(db_session, "data_room_items", category="decks", title="Decks and Collaterals", embed_url=PUBLISHED, created_at=now, updated_at=now)
    counts = await reader.read_data_room(db_session, user_id=await make_user(db_session, role="sdr"))
    assert counts["problems"] >= 1 and counts["assets"] == 0


def test_a_sheets_rows_become_assets_with_their_links():
    tabs = [google.SheetTab("Videos", [
        [google.Cell("Title"), google.Cell("Description"), google.Cell("Link")],
        [google.Cell("Leave module demo"), google.Cell("Shows policies configured in minutes"), google.Cell("Watch", ["https://www.loom.com/share/abc"])],
        [google.Cell(""), google.Cell(""), google.Cell("")],
        [google.Cell("Payroll deck"), google.Cell(""), google.Cell("https://drive.google.com/file/d/FILEID1234567890abcdefgh/view")],
    ])]
    assets = reader.assets_from_sheet(tabs, item_id="item", category="demo_recordings")
    assert [(a.title, a.url) for a in assets] == [("Leave module demo", "https://www.loom.com/share/abc"),
                                                  ("Payroll deck", "https://drive.google.com/file/d/FILEID1234567890abcdefgh/view")]
    assert assets[1].file_id == "FILEID1234567890abcdefgh" and assets[1].remote_id == "file:FILEID1234567890abcdefgh"
    assert "Description: Shows policies configured in minutes" in assets[0].words
    assert reader.file_id_of(PUBLISHED) is None and reader.file_id_of(DOC) == "DOCUMENT1234567890abcdefgh"
