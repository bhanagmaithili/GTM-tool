"""Reddit's official API, read only, for the community scout: the newest posts of a subreddit.

Signs in as the app alone (client credentials, HTTP Basic client id and secret), so no Reddit login or refresh token is stored. The only requests are the token POST and GET
oauth.reddit.com/r/<sub>/new. Nothing is posted, voted or changed. Reddit refuses plain page reads from datacentre addresses; this is the supported way in.
UNVERIFIED against a real Reddit app (none registered yet): Test connection is where a wrong guess shows first, with a plain message.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
BASE = "https://oauth.reddit.com"
USER_AGENT = "beacon-crm-community-reader/1.0 (read-only)"
_TIMEOUT = 20
SUB = re.compile(r"^[A-Za-z0-9_]{2,21}$")


def _said(response: httpx.Response) -> str:
    """Reddit's own error word from an answer (e.g. invalid_client, Unauthorized), cut to plain characters and 60 long; never anything else from the answer."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    word = body["error"] if isinstance(body.get("error"), str) and body["error"] else body.get("message") or ""  # Reddit sometimes sends the number as "error" and the word as "message"
    return re.sub(r"[^A-Za-z0-9_ .:-]", "", str(word))[:60].strip()


class RedditApi:
    def __init__(self, client_id: str, client_secret: str, http: httpx.AsyncClient | None = None, user_agent: str | None = None, test_sub: str | None = None) -> None:
        self._id, self._secret, self._http = (client_id or "").strip(), (client_secret or "").strip(), http
        self._agent = (user_agent or "").strip()[:200] or USER_AGENT
        self._test_sub = test_sub if test_sub and SUB.match(test_sub.strip()) else None
        self._token: str | None = None

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        kwargs.setdefault("headers", {})["User-Agent"] = self._agent
        try:
            if self._http is not None:
                return await self._http.request(method, url, **kwargs)
            async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=False, trust_env=False) as http:
                return await http.request(method, url, **kwargs)
        except httpx.HTTPError as error:
            raise ToolError("Reddit could not be reached.") from error

    async def _bearer(self) -> str:
        if self._token is None:
            response = await self._call("POST", TOKEN_URL, data={"grant_type": "client_credentials"}, auth=(self._id, self._secret), headers={"Accept": "application/json"})
            if response.status_code != 200:
                said = _said(response)
                hint = {400: " Check the app type (script or web) and that both values are pasted whole.", 401: " The client id is the short text under the app name, the secret is the 'secret' line.", 403: " (Reddit blocked app-only access from this address or app)."}.get(response.status_code, "")
                raise ToolError(f"Reddit answered {response.status_code}{' ' + said if said else ''} when signing in.{hint}", access=response.status_code in (400, 401, 403))
            try:
                token = (response.json() or {}).get("access_token")
            except ValueError:
                token = None
            if not token:
                raise ToolError("Reddit sent no access token when signing in.")
            self._token = str(token)
        return self._token

    async def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        response = await self._call("GET", BASE + path, params={**params, "raw_json": "1"}, headers={"Authorization": f"Bearer {await self._bearer()}", "Accept": "application/json"})
        if response.status_code in (401, 403):
            said = _said(response)
            raise ToolError(f"Reddit answered {response.status_code}{' ' + said if said else ''} on the read (the community may be private or banned, or the app has no read access).", access=True)
        if response.status_code == 404:
            raise ToolError("Reddit has no community with that name.")
        if response.status_code == 429:
            raise ToolError("Reddit is rate limiting the CRM; it will be tried again on the next run.")
        if response.status_code != 200:
            raise ToolError(f"Reddit answered {response.status_code}.")
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def check(self) -> None:
        """Signed in and able to read: one post of the configured community (else a public one)."""
        await self._get(f"/r/{self._test_sub or 'popular'}/new", {"limit": "1"})

    async def comment(self, comment_id: str) -> dict[str, Any] | None:
        """One comment by its id (no t1_ prefix): {post_id, author, body, removed} or None when Reddit has no such comment. GET /api/info, read only."""
        if not re.fullmatch(r"[a-z0-9]{3,12}", comment_id or ""):
            return None
        children = ((await self._get("/api/info", {"id": f"t1_{comment_id}"})).get("data") or {}).get("children") or []
        data = (children[0].get("data") or {}) if children and isinstance(children[0], dict) else {}
        if not data:
            return None
        body, author = str(data.get("body") or ""), str(data.get("author") or "")
        removed = body.strip() in ("[removed]", "[deleted]") or author == "[deleted]" or bool(data.get("removed_by_category") or data.get("banned_by"))
        return {"post_id": str(data.get("link_id") or "").removeprefix("t3_"), "author": author, "body": body, "removed": removed}

    async def new_posts(self, sub: str, limit: int = 25) -> list[dict[str, Any]]:
        """The newest posts: {title, body, link, author, comments, created}. ``link`` is the thread address on www.reddit.com."""
        if not SUB.match(sub):
            raise ToolError(f"'{sub}' is not a community name Reddit uses.")
        children = ((await self._get(f"/r/{sub}/new", {"limit": str(limit)})).get("data") or {}).get("children") or []
        out = []
        for child in children:
            post = child.get("data") or {} if isinstance(child, dict) else {}
            if not post.get("permalink") or not post.get("title"):
                continue
            out.append({"title": str(post["title"]), "body": str(post.get("selftext") or ""), "link": "https://www.reddit.com" + str(post["permalink"]), "author": str(post.get("author") or ""),
                        "comments": int(post.get("num_comments") or 0), "created": post.get("created_utc")})  # fmt: skip
        return out
