"""Connect Reddit: one-use 10-minute state, read-only scope, the refresh token lands sealed and is never returned, and every failure leaves the saved token alone. A fake Reddit stands in."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from gtm.integrations import reddit_oauth
from gtm.integrations.brevo import ToolError
from gtm.modules.tool_sync import reddit_connect, service
from gtm.modules.tool_sync.models import ToolConnection
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm import test_gtm_tool_sync as _tool_sync
from tests.gtm.test_gtm_tool_sync import BASE, _admin

sealed = _tool_sync.sealed  # the key-sealing fixture of the tool tests, shared by name

CALLBACK = "/api/v2/oauth/reddit/callback"


async def _ready(api, h):
    await api.put(f"{BASE}/reddit_ads/values", json={"values": {"client_id": "APPID", "client_secret": "APPSECRET", "ad_account_id": "a2_1"}}, headers=h)


async def _state(api, h) -> str:
    url = (await api.post(f"{BASE}/reddit_ads/connect", headers=h)).json()["url"]
    return parse_qs(urlparse(url).query)["state"][0]


def _fake_exchange(monkeypatch, token="REFRESH-1"):
    seen = []

    async def exchange(client_id, client_secret, redirect_uri, code, http=None):
        seen.append((client_id, client_secret, redirect_uri, code))
        if code == "bad":
            raise ToolError("Reddit did not accept the sign-in.", access=True)
        return token

    monkeypatch.setattr(reddit_connect.reddit_oauth, "exchange_code", exchange)
    return seen


async def _secrets_of(db_session):
    row = await db_session.get(ToolConnection, "reddit_ads")
    await db_session.refresh(row)
    return service._secrets(row)


async def test_connect_needs_the_client_id_and_secret_and_asks_for_read_only_access(api, db_session, sealed):
    h = await _admin(db_session)
    assert (await api.post(f"{BASE}/reddit_ads/connect", headers=h)).status_code == 422
    await _ready(api, h)
    url = (await api.post(f"{BASE}/reddit_ads/connect", headers=h)).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://www.reddit.com/api/v1/authorize?") and q["scope"] == ["adsread"] and q["duration"] == ["permanent"] and q["client_id"] == ["APPID"]
    assert q["redirect_uri"] == ["http://localhost:8000/api/v2/oauth/reddit/callback"] and "APPSECRET" not in url


async def test_only_marketing_admins_may_start_it(api, db_session, sealed):
    await _admin(db_session)
    _, rep = await _person(db_session, "ae")
    assert (await api.post(f"{BASE}/reddit_ads/connect", headers=rep)).status_code == 403


async def test_the_callback_seals_the_token_once_and_the_state_cannot_be_reused(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _ready(api, h)
    seen = _fake_exchange(monkeypatch)
    state = await _state(api, h)
    first = await api.get(CALLBACK, params={"code": "CODE1", "state": state}, follow_redirects=False)
    assert first.status_code == 302 and first.headers["location"].endswith("/settings/integrations?reddit=connected")
    assert (await _secrets_of(db_session))["refresh_token"] == "REFRESH-1" and seen == [("APPID", "APPSECRET", "http://localhost:8000/api/v2/oauth/reddit/callback", "CODE1")]
    again = await api.get(CALLBACK, params={"code": "CODE2", "state": state}, follow_redirects=False)
    assert again.headers["location"].endswith("reddit=failed") and len(seen) == 1
    listing = (await api.get(BASE, headers=h)).text
    assert "REFRESH-1" not in listing and "APPSECRET" not in listing
    row = await db_session.get(ToolConnection, "reddit_ads")
    assert row.enabled is False and "connect_state" not in row.settings  # connecting never turns it on


async def test_a_wrong_or_missing_state_changes_nothing(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _ready(api, h)
    seen = _fake_exchange(monkeypatch)
    await _state(api, h)
    wrong = await api.get(CALLBACK, params={"code": "C", "state": "not-it"}, follow_redirects=False)
    assert wrong.headers["location"].endswith("reddit=failed")
    for params in ({"code": "C"}, {"state": "x"}, {}):  # nothing to vouch for it: a plain redirect, never a 500
        response = await api.get(CALLBACK, params=params, follow_redirects=False)
        assert response.status_code == 302 and response.headers["location"].endswith("reddit=error")
    assert seen == [] and "refresh_token" not in await _secrets_of(db_session)


async def test_an_expired_state_is_refused_and_used_up(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _ready(api, h)
    seen = _fake_exchange(monkeypatch)
    state = await _state(api, h)
    row = await db_session.get(ToolConnection, "reddit_ads")
    row.settings = {**row.settings, "connect_state": {**row.settings["connect_state"], "expires": (utc_now_naive() - timedelta(minutes=1)).isoformat()}}
    await db_session.commit()
    response = await api.get(CALLBACK, params={"code": "C", "state": state}, follow_redirects=False)
    assert response.headers["location"].endswith("reddit=expired") and seen == []


async def test_declined_or_failed_exchanges_leave_the_saved_token_as_it_was(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _ready(api, h)
    await api.put(f"{BASE}/reddit_ads/values", json={"values": {"refresh_token": "OLD"}}, headers=h)
    _fake_exchange(monkeypatch)
    declined = await api.get(CALLBACK, params={"error": "access_denied", "state": await _state(api, h)}, follow_redirects=False)
    assert declined.headers["location"].endswith("reddit=declined")
    failed = await api.get(CALLBACK, params={"code": "bad", "state": await _state(api, h)}, follow_redirects=False)
    assert failed.headers["location"].endswith("reddit=failed")
    assert (await _secrets_of(db_session))["refresh_token"] == "OLD"


async def test_the_person_who_asked_must_still_be_an_admin(api, db_session, sealed, monkeypatch):
    from gtm.platform.identity import UserRecord

    h = await _admin(db_session)
    await _ready(api, h)
    seen = _fake_exchange(monkeypatch)
    state = await _state(api, h)
    row = await db_session.get(ToolConnection, "reddit_ads")
    user = await db_session.get(UserRecord, __import__("uuid").UUID(row.settings["connect_state"]["user_id"]))
    user.is_active = False
    await db_session.commit()
    assert (await api.get(CALLBACK, params={"code": "C", "state": state}, follow_redirects=False)).headers["location"].endswith("reddit=failed") and seen == []


async def test_the_real_exchange_uses_basic_auth_and_never_leaks_the_secret():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization"), request.content.decode()))
        return httpx.Response(200, json={"refresh_token": "RT", "access_token": "AT"})

    token = await reddit_oauth.exchange_code("ID", "SECRET", "https://x/cb", "CODE", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert token == "RT" and seen[0][0] == "POST" and seen[0][1] == reddit_oauth.TOKEN_URL and seen[0][2].startswith("Basic ")
    assert "grant_type=authorization_code" in seen[0][3] and "SECRET" not in seen[0][3]
    for response in (httpx.Response(400), httpx.Response(200, json={"access_token": "AT"})):
        with pytest.raises(ToolError) as caught:
            await reddit_oauth.exchange_code("ID", "SECRET", "u", "C", httpx.AsyncClient(transport=httpx.MockTransport(lambda r, resp=response: resp)))
        assert "SECRET" not in str(caught.value) and caught.value.access


async def test_a_fault_while_finishing_is_a_redirect_not_a_500(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _ready(api, h)
    state = await _state(api, h)

    async def boom(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(reddit_connect.service, "peek", boom)
    response = await api.get(CALLBACK, params={"code": "C", "state": state}, follow_redirects=False)
    assert response.status_code == 302 and response.headers["location"].endswith("reddit=error")
