"""Publish to a tool, the LinkedIn post: off by default, Ready to post on approval with nothing sent, the author's one Post click, refusals, a founder's post by hand until their own LinkedIn is connected.

A fake stands in for LinkedIn everywhere; the real client is only driven against a made-up transport. No test touches the network.
"""
from __future__ import annotations

import json
import uuid

import httpx
import pytest
from sqlalchemy import text

from gtm.integrations import linkedin_posts as li
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content import tool_publish_linkedin as mod
from gtm.modules.content.tool_publish import NotConnected, ToolSaysNo
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
SLOT = "marketing.social_publish"
PAGE = "5515715"
URN = "urn:li:share:7001"
KEYS = {"client_id": "id-1", "client_secret": "s3cret-value", "refresh_token": "refresh-value"}
SWITCHED_OFF = "This tool's connection is switched off in Settings, Integrations."


class FakeLinkedIn:
    def __init__(self) -> None:
        self.posts: list[tuple[str, str]] = []
        self.refuse: str | None = None
        self.exists = True

    async def create_post(self, author_urn: str, text_: str) -> str:
        if self.refuse:
            raise ToolSaysNo(self.refuse)
        self.posts.append((author_urn, text_))
        return URN

    async def post_exists(self, urn: str) -> bool:
        return self.exists


@pytest.fixture
def linkedin(monkeypatch):
    """The page connection is saved and LinkedIn is a fake."""
    fake = FakeLinkedIn()

    async def saved(session, tool, needed):
        assert (tool, needed) == ("linkedin_page", ("client_id", "client_secret", "refresh_token"))
        return dict(KEYS)

    monkeypatch.setattr(mod, "values_for", saved)
    monkeypatch.setattr(mod, "client_for", lambda values, version=None: fake)
    return fake


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _approved(api, db_session, kind="post", body="Hello from the page"):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Launch post", "kind": kind, "body": body, "approver_id": str(approver)})
    assert made.status_code in (200, 201), made.text
    pid = made.json()["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)).status_code == 200
    return pid, mine, theirs


async def _on(api, db_session, settings=None):
    _, head = await _marketer(db_session, "admin")
    answer = await api.put(f"/api/v2/content-pieces/publish-slots/{SLOT}", headers=head, json={"enabled": True, "settings": settings if settings is not None else {"organization_id": PAGE}})
    assert answer.status_code == 200, answer.text
    return head


async def _view(api, pid, headers):
    return (await api.get(f"/api/v2/content-pieces/{pid}/tool-publish", headers=headers)).json()


async def _slot(api, headers):
    return next(s for s in (await api.get("/api/v2/content-pieces/publish-slots", headers=headers)).json() if s["key"] == SLOT)


async def test_with_the_slot_off_approval_sends_nothing_and_by_hand_still_works(api, db_session, linkedin):
    pid, mine, _ = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["on"], view["state"], view["actions"]) == (False, "none", [])
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).status_code == 409
    assert (await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://www.linkedin.com/feed/update/by-hand/"})).status_code == 200
    assert linkedin.posts == []


async def test_approval_makes_it_ready_to_post_and_sends_nothing(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, theirs = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["tool"], view["state"], view["words"], view["by_tool_only"]) == ("LinkedIn post", "ready", "Ready to post", True)
    assert [(a["name"], a["label"], a["confirm"]) for a in view["actions"]] == [("post", "Post", "This posts it on LinkedIn now, for everyone to see.")]
    assert (await _view(api, pid, theirs))["actions"] == []  # the approver gets no Post button
    assert linkedin.posts == []


async def test_the_authors_click_posts_exactly_once_with_the_linkedin_address(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session)
    done = (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()
    assert (done["status"], done["posted_url"]) == ("posted", f"https://www.linkedin.com/feed/update/{URN}/")
    assert linkedin.posts == [(f"urn:li:organization:{PAGE}", "Hello from the page")]
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], view["url"], bool(view["details"]["watch_until"])) == ("live", "Posted", done["posted_url"], True)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).status_code == 409  # a second click
    assert len(linkedin.posts) == 1


async def test_the_approver_cannot_post_it(api, db_session, linkedin):
    await _on(api, db_session)
    pid, _, theirs = await _approved(api, db_session)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=theirs)).status_code == 403
    assert linkedin.posts == []


async def test_a_refusal_is_kept_as_not_posted_and_can_be_tried_again(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session)
    linkedin.refuse = li.UNKNOWN
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()["status"] == "approved"
    view = await _view(api, pid, mine)
    assert (view["state"], view["words"], [a["name"] for a in view["actions"]]) == ("failed", "Not posted", ["retry"])
    assert view["note"] == "LinkedIn did not answer, so it may or may not be posted. Look on LinkedIn before trying again."
    linkedin.refuse = None
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/retry", headers=mine)
    assert (await _view(api, pid, mine))["state"] == "ready"
    assert linkedin.posts == []  # Try again only makes it ready; posting is still a person's click


async def test_text_over_the_limit_is_refused_before_linkedin_is_asked(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session, body="x" * 3001)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()["status"] == "approved"
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"]) == ("failed", "A LinkedIn post can be 3000 characters at most and this one is 3001. Nothing was sent to LinkedIn.")
    assert linkedin.posts == []


async def test_a_founder_post_without_their_own_linkedin_is_posted_by_hand(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session, kind="founder_post")
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"], view["by_tool_only"]) == ("failed", mod.BY_HAND, False)
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=mine)).json()["status"] == "approved"  # the approval stood
    assert (await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://www.linkedin.com/feed/update/urn:li:share:1/"})).status_code == 200
    assert linkedin.posts == []


async def test_a_founder_post_goes_up_as_the_founder_and_only_they_may_post_it(api, db_session, linkedin, monkeypatch):
    async def own(session, user_id):
        return {**KEYS, "person_id": "AbC123"}

    monkeypatch.setattr(mod, "author_connection", own)
    head = await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session, kind="founder_post")
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=head)).status_code == 403  # an admin does not speak as the founder
    assert linkedin.posts == []
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)).json()["status"] == "posted"
    assert linkedin.posts == [("urn:li:person:AbC123", "Hello from the page")]


async def test_a_missing_page_connection_or_page_id_is_said_plainly(api, db_session, linkedin, monkeypatch):
    head = await _on(api, db_session, {})
    pid, mine, _ = await _approved(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["state"], view["note"]) == ("failed", "An admin has to set the LinkedIn page id on the slot first.")
    slot = await _slot(api, head)
    assert (slot["connected"], slot["why_not"], slot["setting_names"]) == (False, mod.NO_PAGE_ID, ["organization_id", "api_version"])

    async def switched_off(session, tool, needed):
        raise NotConnected(SWITCHED_OFF)

    monkeypatch.setattr(mod, "values_for", switched_off)
    other, theirs, _ = await _approved(api, db_session)
    unconnected = await _view(api, other, theirs)  # switched on but the connection is off: by hand, no failed row, no red note
    assert (unconnected["on"], unconnected["state"], unconnected["note"], unconnected["by_tool_only"], unconnected["actions"]) == (False, "none", None, False, [])
    assert await flow.row_of(db_session, uuid.UUID(other)) is None
    assert (await _slot(api, head))["why_not"] == SWITCHED_OFF
    assert (await api.post(f"/api/v2/content-pieces/{other}/mark-posted", headers=theirs, json={"url": "https://www.linkedin.com/feed/update/urn:li:share:2/"})).status_code == 200


async def test_the_check_says_when_a_post_is_gone_and_never_posts_again(api, db_session, linkedin):
    await _on(api, db_session)
    pid, mine, _ = await _approved(api, db_session)
    await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/post", headers=mine)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish-refresh", headers=mine)).json()["note"] is None  # still up
    linkedin.exists = False
    view = (await api.post(f"/api/v2/content-pieces/{pid}/tool-publish-refresh", headers=mine)).json()
    assert (view["state"], view["note"], view["details"]["removed"], view["details"]["watch_until"]) == ("live", "This post is no longer on LinkedIn.", True, None)
    assert len(linkedin.posts) == 1


def _transport(seen: list[httpx.Request], post_status: int = 201, get_status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "www.linkedin.com":
            return httpx.Response(200, json={"access_token": "tok-abc-123", "expires_in": 5184000})
        if request.method == "GET":
            return httpx.Response(get_status, json={})
        if post_status == 201:
            return httpx.Response(201, headers={"x-restli-id": URN})
        return httpx.Response(post_status, json={"message": "Bearer tok-abc-123 is not allowed", "status": post_status})

    return httpx.MockTransport(handler)


async def test_the_client_sends_what_linkedin_asks_for():
    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=_transport(seen)) as http:
        client = li.LinkedInPosts(**KEYS, http=http)
        assert await client.create_post(f"urn:li:organization:{PAGE}", "Hello (team) #launch") == URN
        assert await client.post_exists(URN) is True
    token, post, get = seen  # one sign-in for the object's life
    assert str(token.url) == "https://www.linkedin.com/oauth/v2/accessToken" and b"grant_type=refresh_token" in token.content
    assert str(post.url) == "https://api.linkedin.com/rest/posts"
    assert (post.headers["authorization"], post.headers["linkedin-version"], post.headers["x-restli-protocol-version"]) == ("Bearer tok-abc-123", li.API_VERSION, "2.0.0")
    assert json.loads(post.content) == {
        "author": f"urn:li:organization:{PAGE}", "commentary": "Hello \\(team\\) #launch", "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    }  # fmt: skip
    assert get.url.raw_path.decode() == "/rest/posts/urn%3Ali%3Ashare%3A7001"
    assert li.post_url(URN) == "https://www.linkedin.com/feed/update/urn:li:share:7001/"
    async with httpx.AsyncClient(transport=_transport([], get_status=404)) as http:
        assert await li.LinkedInPosts(**KEYS, http=http, version="202609").post_exists(URN) is False


@pytest.mark.parametrize(("status", "words"), [(401, li.RECONNECT), (403, li.RECONNECT), (422, "LinkedIn refused the post (422)."), (503, li.UNKNOWN)])
async def test_a_refusal_never_carries_a_key(status, words):
    async with httpx.AsyncClient(transport=_transport([], post_status=status)) as http:
        with pytest.raises(ToolSaysNo) as caught:
            await li.LinkedInPosts(**KEYS, http=http).create_post(f"urn:li:organization:{PAGE}", "Hello")
    said = str(caught.value)
    assert said == words
    assert not any(key in said for key in ("tok-abc-123", KEYS["client_secret"], KEYS["refresh_token"]))


async def test_no_answer_after_sending_says_look_before_trying_again():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.linkedin.com":
            return httpx.Response(200, json={"access_token": "tok-abc-123"})
        raise httpx.ReadTimeout("no answer", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ToolSaysNo, match="may or may not be posted. Look on LinkedIn before trying again."):
            await li.LinkedInPosts(**KEYS, http=http).create_post(f"urn:li:organization:{PAGE}", "Hello")


async def test_an_admin_saves_the_linkedin_addresses_and_marketing_reads_them(api, db_session):
    from tests.gtm.test_gtm_tool_publish_brevo import _marketer

    founder, _ = await _marketer(db_session)
    _, head = await _marketer(db_session, "admin")
    _, member = await _marketer(db_session)
    url = "/api/v2/content-pieces/linkedin-profiles"
    assert (await api.get(url, headers=member)).json() == {"company": None, "people": []}
    body = {"company": "https://www.linkedin.com/company/beacon-li", "people": [{"user_id": str(founder), "url": "https://www.linkedin.com/in/someone"}]}
    assert (await api.put(url, headers=member, json=body)).status_code == 403
    saved = await api.put(url, headers=head, json=body)
    assert saved.status_code == 200 and saved.json()["company"].endswith("/company/beacon-li") and saved.json()["people"][0]["url"].endswith("/in/someone")
    assert (await api.get(url, headers=member)).json()["people"][0]["user_id"] == str(founder)
    for bad in ({"company": "http://www.linkedin.com/company/x"}, {"company": "https://evil.example/linkedin.com"}, {"people": [{"user_id": str(uuid.uuid4()), "url": "https://www.linkedin.com/in/x"}]}):
        assert (await api.put(url, headers=head, json=bad)).status_code == 422
    assert (await api.put(url, headers=head, json={})).json() == {"company": None, "people": []}  # an empty save clears it
