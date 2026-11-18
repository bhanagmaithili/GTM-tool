"""Refresh-token sign-in shared by the tools that use OAuth (LinkedIn, Reddit, Google Ads, YouTube): trade a pasted refresh token for a short-lived access token. Never logs or returns a secret."""

from __future__ import annotations

import httpx

from gtm.integrations.brevo import ToolError

GOOGLE_HINT = (
    " The refresh token must be issued to the SAME OAuth client as the saved client id and secret: in Google's OAuth Playground tick 'Use your own OAuth credentials' "
    "and paste that client id and secret first, then authorize and copy the new refresh token."
)
_TIMEOUT = 30


async def access_token(
    token_url: str,
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    http: httpx.AsyncClient | None = None,
    basic_auth: bool = False,
    tool: str = "The tool",
    scopes: list[str] | None = None,
) -> str:
    """POST the refresh grant and return the access token. ``scopes``, if given, is filled with the permissions the answer names. ``basic_auth`` sends the client id and secret as HTTP Basic (Reddit) instead of in the body."""
    data = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    kwargs: dict = {"data": data, "headers": {"Accept": "application/json"}}
    if basic_auth:
        kwargs["auth"] = (client_id, client_secret)
    else:
        data |= {"client_id": client_id, "client_secret": client_secret}
    try:
        if http is not None:
            response = await http.post(token_url, **kwargs)
        else:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(token_url, **kwargs)
    except httpx.HTTPError as error:
        raise ToolError(f"{tool} could not be reached.") from error
    if response.status_code in (400, 401, 403):
        hint = GOOGLE_HINT if "googleapis.com" in token_url else ""
        raise ToolError(
            f"{tool} did not accept the saved client id, secret and refresh token. Create a fresh refresh token and save it again.{hint}",
            access=True,
        )
    if response.status_code != 200 or not response.json().get("access_token"):
        raise ToolError(f"{tool} answered {response.status_code} when signing in.")
    if scopes is not None:  # what the token was granted, from the same answer: no extra call
        scopes[:] = str(response.json().get("scope") or "").replace(",", " ").split()
    return str(response.json()["access_token"])
