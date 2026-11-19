"""LinkedIn's side of posting: swap the saved refresh token for an access token, put one text post up for a page or a person, and ask whether a post is still there.

It holds no state beyond one object's life, never logs, and never puts a token or a secret in an error's words. It never posts on its own: one call to `create_post` is one post,
and it is never retried here. Every refusal or unreachable answer is a `ToolSaysNo` in plain words that are safe to show a marketer.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from gtm.integrations import linkedin_version
from gtm.modules.content.tool_publish import ToolSaysNo

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
API = "https://api.linkedin.com"
API_VERSION = linkedin_version.DEFAULT  # shared with ads, lead forms and the page; an admin can set a newer one on the slot.
MAX_TEXT = 3000  # LinkedIn's limit for a post's text
_TIMEOUT = 30

RECONNECT = "LinkedIn refused the saved connection. It needs a fresh token or the permission to post; an admin reconnects LinkedIn in Settings, Integrations."
UNREACHABLE = "LinkedIn could not be reached, so nothing was posted. Try again in a little while."
UNKNOWN = "LinkedIn did not answer, so it may or may not be posted. Look on LinkedIn before trying again."
BUSY = "LinkedIn is limiting how much can be posted right now. Try again later."
_RESERVED = re.compile(r"([\\|{}@\[\]()<>*_~])")  # '#' is left alone so a hashtag stays a hashtag


def post_url(urn: str) -> str:
    """Where people read the post."""
    return f"https://www.linkedin.com/feed/update/{urn}/"


def little_text(text: str) -> str:
    """A post's text as LinkedIn wants it: its reserved characters escaped, so brackets and underscores show as typed and nothing after them is cut off."""
    return _RESERVED.sub(r"\\\1", text)


class LinkedInPosts:
    """One saved LinkedIn connection. `http` is for tests; without it each call opens and closes its own connection."""

    def __init__(self, client_id: str, client_secret: str, refresh_token: str, http: httpx.AsyncClient | None = None, *, version: str | None = None) -> None:
        self._client_id, self._client_secret, self._refresh_token = client_id, client_secret, refresh_token
        self._http = http
        self._token: str | None = None
        self.version = version or API_VERSION

    def __repr__(self) -> str:  # never the keys
        return f"LinkedInPosts(version={self.version!r})"

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if self._http is not None:
            return await self._http.request(method, url, **kwargs)
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            return await http.request(method, url, **kwargs)

    def _safe(self, words: str) -> str:
        """LinkedIn's own words, only when none of the keys is in them."""
        keys = [k for k in (self._token, self._client_secret, self._refresh_token) if k]
        return "" if any(k in words for k in keys) else " ".join(words.split())[:300]

    def _said(self, response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return ""
        if not isinstance(body, dict):
            return ""
        return self._safe(str(body.get("message") or body.get("error_description") or ""))

    def _refusal(self, response: httpx.Response, doing: str) -> ToolSaysNo:
        if response.status_code in (401, 403):
            return ToolSaysNo(RECONNECT)
        if response.status_code == 426:
            return ToolSaysNo(linkedin_version.retired(self.version))
        if response.status_code == 429:
            return ToolSaysNo(BUSY)
        said = self._said(response)
        return ToolSaysNo(f"LinkedIn refused {doing} ({response.status_code}){': ' + said if said else '.'}")

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "LinkedIn-Version": self.version, "X-Restli-Protocol-Version": "2.0.0"}

    async def access_token(self) -> str:
        """The access token for this connection, asked for once and kept for this object's life."""
        if self._token:
            return self._token
        form = {"grant_type": "refresh_token", "refresh_token": self._refresh_token, "client_id": self._client_id, "client_secret": self._client_secret}
        try:
            response = await self._send("POST", TOKEN_URL, data=form)
        except httpx.HTTPError:
            raise ToolSaysNo(UNREACHABLE) from None  # 'from None': the request (with the keys in it) stays out of any traceback text
        if response.status_code in (400, 401, 403):
            raise ToolSaysNo(RECONNECT)
        if response.status_code != 200:
            raise ToolSaysNo(f"LinkedIn would not sign the CRM in ({response.status_code}). Nothing was posted.")
        try:
            token = response.json().get("access_token")
        except (ValueError, AttributeError):
            token = None
        if not token:
            raise ToolSaysNo(RECONNECT)
        self._token = str(token)
        return self._token

    async def create_post(self, author_urn: str, text: str) -> str:
        """Put one public text post up as `author_urn` and return the post's URN. Asked once; never retried here."""
        token = await self.access_token()
        body = {
            "author": author_urn,
            "commentary": little_text(text),
            "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        try:
            response = await self._send("POST", f"{API}/rest/posts", headers=self._headers(token), json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise ToolSaysNo(UNREACHABLE) from None  # it never left: nothing was posted
        except httpx.HTTPError:
            raise ToolSaysNo(UNKNOWN) from None  # it may have arrived
        if response.status_code >= 500:
            raise ToolSaysNo(UNKNOWN)
        if response.status_code != 201:
            raise self._refusal(response, "the post")
        urn = response.headers.get("x-restli-id")
        if not urn:
            raise ToolSaysNo(UNKNOWN)  # taken, but LinkedIn did not say which post it is
        return urn

    async def post_exists(self, urn: str) -> bool:
        """Is this post still on LinkedIn. It only reads."""
        token = await self.access_token()
        try:
            response = await self._send("GET", f"{API}/rest/posts/{quote(urn, safe='')}", headers=self._headers(token))
        except httpx.HTTPError:
            raise ToolSaysNo("LinkedIn could not be reached to check on this post.") from None
        if response.status_code == 200:
            return True
        if response.status_code == 404:
            return False
        raise self._refusal(response, "to say whether the post is still up")
