"""Publish to a tool, YouTube video (option B), against a fake YouTube: the card asks for the upload and the link, the pasted link is watched read only, and Live only when the video is public, processed and on our channel. No network, nothing uploaded."""
from __future__ import annotations

import pytest

from gtm.modules.content import tool_publish_youtube as yt
from tests.gtm.test_gtm_tool_publish_brevo import _marketer

PIECES = "/api/v2/content-pieces"
SETTINGS = "/api/v2/content-pieces/settings"
SLOT = "marketing.youtube_publish"
CHANNEL = "UCchannel1234567890abcdef"


class FakeYouTube:
    def __init__(self) -> None:
        self.reads: list[str] = []
        self.videos: dict[str, dict | None] = {}

    async def video(self, video_id: str):
        self.reads.append(video_id)
        return self.videos.get(video_id)


FAKE = FakeYouTube()


@pytest.fixture(autouse=True)
def _youtube(monkeypatch):
    FAKE.__init__()

    async def saved(session, tool, needed):
        assert tool == "youtube"
        return {"client_id": "id", "client_secret": "secret", "refresh_token": "refresh", "channel_id": CHANNEL}

    monkeypatch.setattr(yt, "values_for", saved)
    monkeypatch.setattr(yt, "YouTube", lambda *a: FAKE)


async def _approved_video(api, db_session):
    _, head = await _marketer(db_session, "admin")
    author, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    chain = [{"label": "Script approval", "approver_id": str(raghav), "stage": 1}, {"label": "File approval", "approver_id": str(raghav), "stage": 2}]
    assert (await api.put(SETTINGS, headers=head, json={"chains": {"video": chain}})).status_code == 200
    on = await api.put(f"{PIECES}/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": {"channel_url": "https://www.youtube.com/@beacon"}})
    assert on.status_code == 200, on.text
    pid = (await api.post(PIECES, headers=mine, json={"title": "Demo video", "kind": "video", "body": "Script."})).json()["id"]
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"link": "https://drive.example/final.mp4"})
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()["status"] == "approved"
    return pid, mine


async def _view(api, pid, mine):
    return (await api.get(f"{PIECES}/{pid}/tool-publish", headers=mine)).json()


async def _link(api, pid, mine, link):
    return await api.patch(f"{PIECES}/{pid}/tool-publish", headers=mine, json={"details": {"youtube_link": link}})


def test_a_video_id_is_read_from_every_kind_of_youtube_link():
    ok = "dQw4w9WgXcQ"
    for link in (f"https://www.youtube.com/watch?v={ok}&t=5", f"https://youtu.be/{ok}", f"https://www.youtube.com/shorts/{ok}", f"https://m.youtube.com/live/{ok}", f"https://www.youtube.com/embed/{ok}"):
        assert yt.video_id(link) == ok
    for bad in ("", "https://example.com/watch?v=" + ok, "https://www.youtube.com/@beacon", "https://www.youtube.com/watch?v=short", "not a link"):
        assert yt.video_id(bad) is None


async def test_after_final_approval_the_card_asks_for_the_upload_and_the_link_and_nothing_is_called(api, db_session):
    pid, mine = await _approved_video(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["slot"], view["state"], view["words"], view["note"], view["by_tool_only"], view["open_url"]) == (SLOT, "staged", "Upload on YouTube", yt.ASK, True, "https://www.youtube.com/@beacon")
    assert (view["detail_names"], view["can_edit_details"], view["actions"]) == (["youtube_link"], True, [])
    assert FAKE.reads == []


async def test_a_private_video_is_uploaded_not_public_and_a_public_processed_one_on_our_channel_is_live(api, db_session):
    pid, mine = await _approved_video(api, db_session)
    ident = "dQw4w9WgXcQ"
    assert (await _link(api, pid, mine, f"https://youtu.be/{ident}")).status_code == 200
    FAKE.videos[ident] = {"channel_id": CHANNEL, "title": "Demo video", "privacy": "private", "upload": "processed", "published_at": None}
    assert (await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)).json() == {"checked": 1, "changed": 1}
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"]) == ("staged", "Uploaded, still private.")
    FAKE.videos[ident]["privacy"] = "public"
    await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], view["url"]) == ("live", "Public on YouTube", f"https://www.youtube.com/watch?v={ident}")
    piece = (await api.get(f"{PIECES}/{pid}", headers=mine)).json()
    assert (piece["status"], piece["posted_url"]) == ("posted", f"https://www.youtube.com/watch?v={ident}")


async def test_a_video_on_another_channel_a_missing_one_and_a_bad_link_are_said_in_words_and_never_live(api, db_session):
    pid, mine = await _approved_video(api, db_session)
    ident = "dQw4w9WgXcQ"
    assert (await _link(api, pid, mine, "https://example.com/x")).status_code == 200
    await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)
    assert "isn't a YouTube video link" in (await _view(api, pid, mine))["note"]
    await _link(api, pid, mine, f"https://youtu.be/{ident}")
    await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)
    assert "no video with that link" in (await _view(api, pid, mine))["note"]
    FAKE.videos[ident] = {"channel_id": "UCsomeoneelse", "title": "x", "privacy": "public", "upload": "processed", "published_at": None}
    await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)
    view = await _view(api, pid, mine)
    assert view["state"] == "staged" and "another channel" in view["note"]


async def test_an_unprocessed_public_video_is_not_live_yet_and_the_client_can_only_read(api, db_session):
    pid, mine = await _approved_video(api, db_session)
    ident = "dQw4w9WgXcQ"
    await _link(api, pid, mine, f"https://youtu.be/{ident}")
    FAKE.videos[ident] = {"channel_id": CHANNEL, "title": "x", "privacy": "public", "upload": "uploaded", "published_at": None}
    await api.post(f"{PIECES}/tool-publish-refresh", headers=mine)
    assert (await _view(api, pid, mine))["state"] == "staged"
    from gtm.integrations import youtube

    names = {n for n in dir(youtube.YouTube) if not n.startswith("_")}
    assert names == {"channel", "video", "week"}  # reads only: nothing uploads, publishes or changes privacy


async def test_a_built_slot_whose_row_is_missing_is_made_off_and_listed_so_an_admin_can_switch_it_on(api, db_session):
    from sqlalchemy import text

    _, member = await _marketer(db_session)
    _, head = await _marketer(db_session, "admin")
    await db_session.execute(text("DELETE FROM content_publish_slots WHERE key = :k"), {"k": SLOT})
    await db_session.flush()
    listed = (await api.get(f"{PIECES}/publish-slots", headers=member)).json()
    youtube = [s for s in listed if s["key"] == SLOT]
    assert len(youtube) == 1 and youtube[0]["tool"] == "YouTube video" and youtube[0]["enabled"] is False and youtube[0]["setting_names"] == ["channel_url"]
    assert (await api.put(f"{PIECES}/publish-slots/{SLOT}", headers=head, json={"enabled": True})).status_code == 200
    assert [s["enabled"] for s in (await api.get(f"{PIECES}/publish-slots", headers=member)).json() if s["key"] == SLOT] == [True]


async def test_a_youtube_slot_that_is_on_with_no_youtube_connection_leaves_the_video_to_be_posted_by_hand(api, db_session, monkeypatch):
    from gtm.modules.content import tool_publish_flow as flow
    from gtm.modules.content.tool_publish import NotConnected

    async def off(session, tool, needed):
        raise NotConnected("This tool's connection is switched off in Settings, Integrations.")

    monkeypatch.setattr(yt, "values_for", off)
    pid, mine = await _approved_video(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["on"], view["state"], view["note"], view["by_tool_only"], view["actions"]) == (False, "none", None, False, [])
    assert await flow.row_of(db_session, __import__('uuid').UUID(pid)) is None  # no failed row
    posted = await api.post(f"{PIECES}/{pid}/mark-posted", headers=mine, json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"})
    assert posted.status_code == 200 and posted.json()["status"] == "posted"  # and the hand path works
