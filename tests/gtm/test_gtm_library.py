"""Data room, rebuilt: the links people paste, the page's read, edits open to the team, and usage."""
from __future__ import annotations

import datetime as dt

import pytest

from gtm.modules.library import links
from tests.gtm.factories import bearer, insert_row, make_user, token_for

THUMB = "https://drive.google.com/thumbnail?id={}&sz=w640"


@pytest.mark.parametrize(("url", "kind", "preview", "thumbnail"), [
    ("https://docs.google.com/presentation/d/1AbcDEFghiJKL/edit#slide=id.p", "slides", "https://docs.google.com/presentation/d/1AbcDEFghiJKL/preview", THUMB.format("1AbcDEFghiJKL")),
    ("https://docs.google.com/document/d/1LHK5CihuSz86/edit?usp=sharing", "doc", "https://docs.google.com/document/d/1LHK5CihuSz86/preview", THUMB.format("1LHK5CihuSz86")),
    ("https://docs.google.com/spreadsheets/d/1XyzXyzXyz12/edit?gid=0", "sheet", "https://docs.google.com/spreadsheets/d/1XyzXyzXyz12/preview", THUMB.format("1XyzXyzXyz12")),
    ("https://docs.google.com/forms/d/1FormFormForm/viewform", "form", "https://docs.google.com/forms/d/1FormFormForm/viewform?embedded=true", THUMB.format("1FormFormForm")),
    ("https://docs.google.com/presentation/d/e/2PACX-1vPublished/pub", "slides", "https://docs.google.com/presentation/d/e/2PACX-1vPublished/pub", None),
    ("https://drive.google.com/file/d/11Zn3k6G-20G12Yvj/view?usp=sharing", "file", "https://drive.google.com/file/d/11Zn3k6G-20G12Yvj/preview", THUMB.format("11Zn3k6G-20G12Yvj")),
    ("https://drive.google.com/open?id=11Zn3k6G-20G12Yvj", "file", "https://drive.google.com/file/d/11Zn3k6G-20G12Yvj/preview", THUMB.format("11Zn3k6G-20G12Yvj")),
    ("https://drive.google.com/drive/folders/1FolderFolderF", "folder", "https://drive.google.com/embeddedfolderview?id=1FolderFolderF#grid", None),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "video", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"),
    ("https://youtu.be/dQw4w9WgXcQ", "video", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"),
    ("https://www.loom.com/share/0123456789abcdef0123456789abcdef", "video", "https://www.loom.com/embed/0123456789abcdef0123456789abcdef", None),
    ("https://vimeo.com/123456", "video", "https://player.vimeo.com/video/123456", None),
    ("https://beacon.li/files/case-study.PDF", "pdf", "https://beacon.li/files/case-study.PDF", None),
    ("https://beacon.li/customers", "link", "https://beacon.li/customers", None),
    ("javascript:alert(1)", "link", None, None),
])  # fmt: skip
def test_pasted_links_preview_the_way_each_service_allows(url, kind, preview, thumbnail):
    link = links.inspect(url)
    assert (link.kind, link.preview_url, link.thumbnail_url) == (kind, preview, thumbnail)


async def test_the_page_reads_classic_items_with_their_categories_and_the_pipeline(api, db_session):
    maithili = await make_user(db_session, role="ae", name="Maithili Rao")
    added = dt.datetime(2026, 8, 17, 10, 0)
    # A row as the classic app wrote it, before migration 161's columns existed.
    await insert_row(db_session, "data_room_items", category="decks", title="Beacon pitch deck", embed_url="https://docs.google.com/presentation/d/1PitchDeck123/preview",
                     created_by_id=maithili, created_at=added, updated_at=added)  # fmt: skip

    body = (await api.get("/api/v2/library", headers=bearer(token_for(maithili, "ae")))).json()

    item = next(i for i in body["items"] if i["title"] == "Beacon pitch deck")
    assert item["kind"] == "slides" and item["preview_url"].endswith("/1PitchDeck123/preview") and item["created_by"]["name"] == "Maithili Rao"
    assert (item["internal"], item["pinned"], item["stages"], item["tags"], item["uses"]) == (False, False, [], [], 0)
    assert item["created_at"].startswith("2026-08-17T10:00:00") and item["created_at"].endswith(("Z", "+00:00"))
    assert [c["value"] for c in body["categories"]] == ["documentation", "decks", "videos", "demo_recordings", "post_poc_collaterals"]
    assert any(stage["id"] == "poc_wip" and stage["label"] == "POC WIP" for stage in body["stages"])


async def test_anyone_on_the_team_adds_edits_and_removes_items(api, db_session):
    ada = token_for(await make_user(db_session, role="ae", name="Ada Lovelace"), "ae")
    sam = token_for(await make_user(db_session, role="sdr", name="Sam Rep"), "sdr")
    doc = {"title": "  Security answers  ", "url": "https://docs.google.com/document/d/1SecurityDoc12/edit", "category": "documentation",
           "stages": ["poc_wip", "poc_wip"], "tags": ["SOC 2", "soc 2", " InfoSec "]}  # fmt: skip

    made = await api.post("/api/v2/library/items", json=doc, headers=bearer(ada))
    deck = (await api.post("/api/v2/library/items", json={"title": "Build vs Buy", "url": "https://docs.google.com/presentation/d/1BuildVsBuy1/edit", "category": "decks"},
                           headers=bearer(ada))).json()  # fmt: skip

    item = made.json()
    # Knowledge-pool docs start internal; decks start shareable.
    assert made.status_code == 201 and item["title"] == "Security answers" and item["internal"] is True and deck["internal"] is False
    assert item["stages"] == ["poc_wip"] and item["tags"] == ["SOC 2", "InfoSec"] and item["created_by"]["name"] == "Ada Lovelace"

    edited = await api.patch(f"/api/v2/library/items/{item['id']}", json={"pinned": True, "description": "What infosec asks in a POC", "internal": False}, headers=bearer(sam))
    cleared = (await api.patch(f"/api/v2/library/items/{item['id']}", json={"description": None}, headers=bearer(sam))).json()

    assert edited.status_code == 200 and edited.json()["pinned"] and edited.json()["description"] == "What infosec asks in a POC" and not edited.json()["internal"]
    assert cleared["description"] is None and cleared["pinned"] and cleared["title"] == "Security answers" and cleared["tags"] == ["SOC 2", "InfoSec"]

    refused = [await api.post("/api/v2/library/items", json={**doc, **change}, headers=bearer(ada))
               for change in ({"url": "javascript:alert(1)"}, {"category": "memes"}, {"stages": ["nowhere"]}, {"title": "   "})]  # fmt: skip
    assert [r.status_code for r in refused] == [422, 422, 422, 422]
    assert "pipeline" in refused[2].text and "categories" in refused[1].text

    assert (await api.delete(f"/api/v2/library/items/{deck['id']}", headers=bearer(sam))).status_code == 204
    assert (await api.delete(f"/api/v2/library/items/{deck['id']}", headers=bearer(sam))).status_code == 404


async def test_opening_or_copying_counts_as_a_use_without_editing_the_item(api, db_session):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    item = (await api.post("/api/v2/library/items", json={"title": "Demo video", "url": "https://youtu.be/dQw4w9WgXcQ", "category": "videos"}, headers=bearer(rep))).json()

    for _ in range(2):
        assert (await api.post(f"/api/v2/library/items/{item['id']}/used", headers=bearer(rep))).status_code == 204

    after = next(i for i in (await api.get("/api/v2/library", headers=bearer(rep))).json()["items"] if i["id"] == item["id"])
    assert after["uses"] == 2 and after["last_used_at"] and after["updated_at"] == item["updated_at"]
    assert after["thumbnail_url"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"


async def test_a_pasted_link_says_what_it_is_and_where_it_usually_goes(api, db_session):
    rep = token_for(await make_user(db_session, role="ae"), "ae")

    async def inspect(url: str) -> dict:
        return (await api.get("/api/v2/library/link", params={"url": url}, headers=bearer(rep))).json()

    deck = await inspect("https://docs.google.com/presentation/d/1Deck12345678/edit")
    assert deck == {"kind": "slides", "preview_url": "https://docs.google.com/presentation/d/1Deck12345678/preview",
                    "thumbnail_url": THUMB.format("1Deck12345678"), "category": "decks"}  # fmt: skip
    assert (await inspect("https://youtu.be/dQw4w9WgXcQ"))["category"] == "videos"
    assert (await inspect("https://drive.google.com/drive/folders/1FolderFolderF"))["category"] is None
