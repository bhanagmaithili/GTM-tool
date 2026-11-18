"""Reddit's consent flow for the Ads API, READ ONLY: the authorize link, and the one-time code traded for a refresh token.

The scope asked for is read-only (``adsread``); no scope that can create or change anything is ever requested. Client id and secret are sent as HTTP Basic, as Reddit requires.
UNVERIFIED against a real Reddit app (API access approval is pending). Secrets are never logged or put in an error message.
"""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from gtm.integrations.brevo import ToolError

AUTHORIZE_URL = "https://www.reddit.com/api/v1/authorize"
TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
SCOPE = "adsread"
USER_AGENT = "beacon-crm-reporting/1.0 (read-only ad reporting)"
_TIMEOUT = 30


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode({"client_id": client_id, "response_type": "code", "state": state, "redirect_uri": redirect_uri, "duration": "permanent", "scope": SCOPE})
    return f"{AUTHORIZE_URL}?{query}"


async def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str, http: httpx.AsyncClient | None = None) -> str:
    """Trade the one-time code for the refresh token. Raises ToolError with a plain message; the code, secret and token are never in it."""
    kwargs = {"data": {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}, "auth": (client_id, client_secret), "headers": {"Accept": "application/json", "User-Agent": USER_AGENT}}
    try:
        if http is not None:
            response = await http.post(TOKEN_URL, **kwargs)
        else:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(TOKEN_URL, **kwargs)
    except httpx.HTTPError as error:
        raise ToolError("Reddit could not be reached.") from error
    if response.status_code != 200:
        raise ToolError("Reddit did not accept the sign-in. Check the client id, the secret and that the redirect address is registered on the Reddit app.", access=True)
    body = response.json()
    token = body.get("refresh_token") if isinstance(body, dict) else None
    if not token:
        raise ToolError("Reddit answered without a refresh token. Connect again; the app must ask for a permanent login.", access=True)
    return str(token)
