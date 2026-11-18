# ruff: noqa: F811  (the sealed fixture is imported from test_gtm_tool_sync and named as a test argument)
"""The Reddit reader: Reddit's official API (read only) for the community scout. A fake Reddit only, no live call. Not connected = the scout says so plainly and falls back to the plain page read."""
from __future__ import annotations

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.reddit_api import RedditApi
from gtm.modules.marketing_plan import audits_in_community_scout as scout_in
from gtm.modules.marketing_plan import audits_run, page_text
from gtm.modules.marketing_plan.audit_models import AuditRecord
from gtm.modules.tool_sync import reddit_api_spec, service
from tests.gtm.test_gtm_tool_sync import sealed  # noqa: F401

POSTS = {"data": {"children": [
    {"data": {"title": "How do you cut ERP implementation time?", "selftext": "We are 40 people.\n\nAny tips?", "permalink": "/r/ERP/comments/abc/how_do_you/", "author": "dana", "num_comments": 3, "created_utc": 1763400000}},
    {"data": {"title": "no link post", "selftext": "", "permalink": "", "author": "x"}},
]}}


def _http(seen, *, token=200, listing=200):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization", "")[:6]))
        if request.url.host == "www.reddit.com":
            return httpx.Response(token, json={"access_token": "tok", "token_type": "bearer"})
        return httpx.Response(listing, json=POSTS)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_the_reader_signs_in_as_the_app_and_only_reads_posts():
    seen: list = []
    posts = await RedditApi("id", "secret", http=_http(seen)).new_posts("ERP")
    assert posts == [{"title": "How do you cut ERP implementation time?", "body": "We are 40 people.\n\nAny tips?", "link": "https://www.reddit.com/r/ERP/comments/abc/how_do_you/", "author": "dana", "comments": 3, "created": 1763400000}]
    assert [m for m, _, _ in seen] == ["POST", "GET"] and "/api/v1/access_token" in seen[0][1] and seen[0][2] == "Basic " and seen[1][1].startswith("https://oauth.reddit.com/r/ERP/new") and seen[1][2] == "Bearer"
    with pytest.raises(ToolError, match="not a community name"):
        await RedditApi("id", "secret", http=_http([])).new_posts("../etc")


@pytest.mark.parametrize(("token", "listing", "words"), [(401, 200, "did not accept the saved client id"), (200, 403, "refused the read"), (200, 429, "rate limiting"), (200, 404, "no community"), (200, 500, "answered 500")])
async def test_the_reader_says_plainly_why_it_could_not_read(token, listing, words):
    with pytest.raises(ToolError, match=words):
        await RedditApi("id", "secret", http=_http([], token=token, listing=listing)).new_posts("ERP")


async def _scout_with_watch(db_session, text="r/ERP"):
    await audits_run.load_known(db_session)
    from sqlalchemy import select

    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "community_scout"))
    audit.watch = text
    await db_session.commit()


async def test_a_subreddit_is_read_through_the_api_when_the_connection_is_saved_and_on(db_session, sealed, monkeypatch):
    await _scout_with_watch(db_session, "r/ERP\nforum.example.com")
    assert await reddit_api_spec.client_for(db_session) is None  # nothing saved
    await service.save_values(db_session, "reddit_api", {"client_id": "id", "client_secret": "secret"})
    assert await reddit_api_spec.client_for(db_session) is None  # saved but switched off
    await service.set_enabled(db_session, "reddit_api", True)
    await db_session.commit()
    seen: list = []
    monkeypatch.setattr(reddit_api_spec, "_client", lambda values: RedditApi(values["client_id"], values["client_secret"], http=_http(seen)))
    fetched: list = []

    async def fake(url, hosts=(), client=None, public=False):
        fetched.append(url)
        return {"item_id": url, "url": url, "text": "A forum question"}

    monkeypatch.setattr(page_text, "fetch", fake)
    data, skip = await scout_in.inputs(db_session, None, None)
    assert skip is None and fetched == ["https://forum.example.com"]  # the subreddit never goes through the plain page read
    reddit_page = data["pages"][0]
    assert reddit_page["url"] == "https://www.reddit.com/r/ERP/new/" and "thread: https://www.reddit.com/r/ERP/comments/abc/how_do_you/" in reddit_page["text"] and "dana, 3 replies" in reddit_page["text"] and "error" not in reddit_page
    assert [m for m, _, _ in seen] == ["POST", "GET"]


async def test_a_refused_read_is_an_error_on_that_page_and_the_run_is_skipped_when_nothing_could_be_read(db_session, sealed, monkeypatch):
    await _scout_with_watch(db_session, "r/ERP")
    await service.save_values(db_session, "reddit_api", {"client_id": "id", "client_secret": "secret"})
    await service.set_enabled(db_session, "reddit_api", True)
    await db_session.commit()
    monkeypatch.setattr(reddit_api_spec, "_client", lambda values: RedditApi("id", "secret", http=_http([], listing=429)))
    data, skip = await scout_in.inputs(db_session, None, None)
    assert data == {} and skip.startswith("No data yet") and "rate limiting" in skip


async def test_without_the_connection_the_scout_says_reddit_is_not_connected_and_tries_the_plain_read(db_session, monkeypatch):
    await _scout_with_watch(db_session, "r/ERP")
    tried: list = []

    async def refused(url, hosts=(), client=None, public=False):
        tried.append(url)
        return {"item_id": url, "url": url, "text": "", "error": "page answered 403"}

    monkeypatch.setattr(page_text, "fetch", refused)
    data, skip = await scout_in.inputs(db_session, None, None)
    assert tried == ["https://www.reddit.com/r/ERP/new/"] and data == {}
    assert skip == f"No data yet: {scout_in.NOT_CONNECTED}, and every community on the watch list is a Reddit one." and "Reddit is not connected" in skip
    await _scout_with_watch(db_session, "r/ERP\nforum.example.com")  # a mixed list: the reason names each page
    monkeypatch.setattr(page_text, "fetch", refused)
    _, skip = await scout_in.inputs(db_session, None, None)
    assert "Reddit is not connected" in skip and "forum.example.com" in skip


def test_the_subreddit_forms():
    assert [scout_in.subreddit(x) for x in ("r/ERP", "/r/ERP/", "https://www.reddit.com/r/ERP/new/", "https://old.reddit.com/r/ERP", "forum.example.com", "https://example.com/r/x")] == ["ERP", "ERP", "ERP", "ERP", None, None]
