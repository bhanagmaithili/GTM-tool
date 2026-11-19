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
            return httpx.Response(token, json={"access_token": "tok", "token_type": "bearer"} if token == 200 else {"error": "invalid_client", "message": "Unauthorized"} if token == 401 else {"error": 403, "message": "Blocked <script>"})
        return httpx.Response(listing, json=POSTS)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_the_reader_signs_in_as_the_app_and_only_reads_posts():
    seen: list = []
    posts = await RedditApi("id", "secret", http=_http(seen)).new_posts("ERP")
    assert posts == [{"title": "How do you cut ERP implementation time?", "body": "We are 40 people.\n\nAny tips?", "link": "https://www.reddit.com/r/ERP/comments/abc/how_do_you/", "author": "dana", "comments": 3, "created": 1763400000}]
    assert [m for m, _, _ in seen] == ["POST", "GET"] and "/api/v1/access_token" in seen[0][1] and seen[0][2] == "Basic " and seen[1][1].startswith("https://oauth.reddit.com/r/ERP/new") and seen[1][2] == "Bearer"
    with pytest.raises(ToolError, match="not a community name"):
        await RedditApi("id", "secret", http=_http([])).new_posts("../etc")


@pytest.mark.parametrize(("token", "listing", "words"), [(401, 200, "Reddit answered 401 invalid_client when signing in"), (403, 200, r"Reddit answered 403 Blocked script when signing in.*blocked app-only access"), (200, 403, "Reddit answered 403 on the read"), (200, 429, "rate limiting"), (200, 404, "no community"), (200, 500, "answered 500")])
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


# ---- the answer check, CRM-side, for Reddit answers --------------------------------------------------------------------------------------------------------

from gtm.modules.community_watch import answer_check  # noqa: E402
from tests.gtm.test_gtm_community_watch import CARDS, _card  # noqa: E402
from tests.gtm.test_gtm_marketing_audits import BASE, _plan  # noqa: E402
from tests.gtm.test_gtm_marketing_control import _person  # noqa: E402

THREAD = "https://www.reddit.com/r/ERP/comments/abc/how_do_you/"
MINE = THREAD + "cm1"
INFO = {"cm1": {"link_id": "t3_abc", "author": "us", "body": "Try phasing the rollout."}, "gone": {"link_id": "t3_abc", "author": "[deleted]", "body": "[deleted]"},
        "mod": {"link_id": "t3_abc", "author": "us", "body": "[removed]"}, "other": {"link_id": "t3_zzz", "author": "us", "body": "hi"}}


def _info_http(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if request.url.host == "www.reddit.com":
            return httpx.Response(200, json={"access_token": "tok"})
        wanted = request.url.params.get("id", "").removeprefix("t1_")
        data = INFO.get(wanted)
        return httpx.Response(200, json={"data": {"children": [{"data": data}] if data else []}})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_reddit_links_are_read_into_post_and_comment():
    assert answer_check.reddit_ids(MINE + "?context=3") == ("abc", "cm1") and answer_check.reddit_ids(THREAD) == ("abc", None) and answer_check.reddit_ids("https://example.com/x") == (None, None)
    assert answer_check.is_reddit(THREAD) and answer_check.is_reddit("https://old.reddit.com/r/x") and not answer_check.is_reddit("https://notreddit.com/x")


async def test_a_reddit_answer_is_verified_only_when_the_comment_is_live_on_that_thread(monkeypatch):
    seen: list = []
    client = RedditApi("id", "secret", http=_info_http(seen))

    class C:
        thread_url = THREAD

        def __init__(self, url):
            self.answer_url = url

    verdict = lambda url: answer_check.verify_reddit(C(url), client)  # noqa: E731
    assert await verdict(THREAD + "cm1") == ("verified", None)
    assert await verdict(THREAD + "gone") == ("unverified", "the comment was removed or deleted") and await verdict(THREAD + "mod") == ("unverified", "the comment was removed or deleted")
    assert (await verdict(THREAD + "nope"))[1] == "Reddit has no comment at that link" and (await verdict(THREAD + "other"))[1].startswith("the comment is on a different thread")
    assert (await verdict(THREAD))[0] == "unverified" and (await verdict("https://redd.it/xyz"))[0] == "not_checked"
    assert {m for m, _ in seen} == {"POST", "GET"} and all("/api/info" in u or "access_token" in u for _, u in seen)  # only the token and reads


async def test_mark_answered_on_a_reddit_card_is_checked_at_once_through_the_reddit_connection(api, db_session, sealed, monkeypatch):
    owner, _ = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    me, mine = await _person(db_session, "marketing")
    card = await _card(api, mine, me, THREAD)
    first = (await api.post(f"{CARDS}/{card['id']}/answered", headers=mine, json={"answer_url": MINE})).json()
    assert first["check_status"] == "not_checked" and "Reddit is not connected" in first["check_label"]  # no credentials yet: never shown as verified
    await service.save_values(db_session, "reddit_api", {"client_id": "id", "client_secret": "secret"})
    await service.set_enabled(db_session, "reddit_api", True)
    await db_session.commit()
    monkeypatch.setattr(reddit_api_spec, "_client", lambda values: RedditApi("id", "secret", http=_info_http([])))
    second = (await _card(api, mine, me, THREAD + "x/"))
    done = (await api.post(f"{CARDS}/{second['id']}/answered", headers=mine, json={"answer_url": MINE})).json()
    assert done["check_status"] == "verified" and done["check_label"] == "Verified live"
    # the daily check run catches the first card up, with no Studio agent and no Studio call
    from gtm.modules.marketing_plan import audits_run as runs

    await runs.load_known(db_session)
    ceo_h = (await _person(db_session, "ceo"))[1]
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo_h)
    await api.patch(f"{BASE}/audits/answer_check", json={"enabled": True}, headers=ceo_h)
    run = (await api.post(f"{BASE}/audits/answer_check/run", headers=ceo_h)).json()
    assert run["status"] == "succeeded" and run["summary"] == "Reddit answers: 1 verified, 0 not verified, 0 not checked."
    again = [c for c in (await api.get(CARDS, headers=mine)).json() if c["id"] == card["id"]][0]
    assert again["check_status"] == "verified"


async def test_the_client_id_and_secret_are_trimmed_and_never_in_an_error():
    seen: list = []
    client = RedditApi("  id123 \n", "\tsecret456  ", http=_http(seen, token=401))
    with pytest.raises(ToolError) as problem:
        await client.new_posts("ERP")
    assert "secret456" not in str(problem.value) and "id123" not in str(problem.value) and "Blocked" not in str(problem.value)
    ok: list = []
    ok_client = RedditApi("  id123 \n", "\tsecret456  ", http=_http(ok))
    await ok_client.new_posts("ERP")
    assert ok_client._id == "id123" and ok_client._secret == "secret456"
