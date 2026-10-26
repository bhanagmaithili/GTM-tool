"""Gmail / Calendar / Drive connect `state` (S5 c).

* Every state carries a random id and is burned on first use (Redis), within
  its 15-minute lifetime — a captured consent link can't be replayed.
* When the SPA and the API share an origin (production and staging), the state
  is also bound to the browser that asked for it with an HttpOnly cookie, so
  a teammate can't send someone a consent link minted for their own account
  and have the victim's mailbox land on it. The docker dev stack serves the SPA
  and API from different ports; the browser never stores a cookie from that
  cross-origin XHR, so there the state is single-use + TTL only.
"""
from __future__ import annotations

import pytest

from app.config import settings
from app.core import one_time
from app.services import gmail_oauth

from tests.redis_fakes import FakeAsyncRedis

SAME_ORIGIN = ("https://gtm.example.invalid", "https://gtm.example.invalid/api/v1/settings/email-sync/google/callback")
CROSS_ORIGIN = ("http://localhost:8080", "http://localhost:8000/api/v1/settings/email-sync/google/callback")


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeAsyncRedis()
    monkeypatch.setattr(one_time, "_client", lambda: fake)
    return fake


def _deploy(monkeypatch, origins):
    frontend, redirect = origins
    monkeypatch.setattr(settings, "FRONTEND_URL", frontend)
    monkeypatch.setattr(settings, "GMAIL_OAUTH_REDIRECT_URI", redirect)


def test_binding_is_on_only_when_spa_and_api_share_an_origin(monkeypatch):
    _deploy(monkeypatch, SAME_ORIGIN)
    assert gmail_oauth.connect_state_bound_to_browser() is True
    _deploy(monkeypatch, CROSS_ORIGIN)
    assert gmail_oauth.connect_state_bound_to_browser() is False


async def test_bound_state_needs_the_matching_cookie_and_works_once(monkeypatch, fake_redis):
    _deploy(monkeypatch, SAME_ORIGIN)
    state, nonce = gmail_oauth.new_connect_state("user-1", flow="personal")
    assert nonce
    assert await gmail_oauth.consume_connect_state(state, browser_nonce=None) is None
    assert await gmail_oauth.consume_connect_state(state, browser_nonce="another-browser") is None
    payload = await gmail_oauth.consume_connect_state(state, browser_nonce=nonce)
    assert payload and payload["sub"] == "user-1" and payload["flow"] == "personal"
    # Replaying the same state (even from the right browser) fails.
    assert await gmail_oauth.consume_connect_state(state, browser_nonce=nonce) is None


async def test_unbound_deployments_still_get_single_use(monkeypatch, fake_redis):
    _deploy(monkeypatch, CROSS_ORIGIN)
    state, nonce = gmail_oauth.new_connect_state("user-1", flow="shared")
    assert nonce is None
    assert (await gmail_oauth.consume_connect_state(state, browser_nonce=None))["sub"] == "user-1"
    assert await gmail_oauth.consume_connect_state(state, browser_nonce=None) is None


async def test_a_wrong_cookie_does_not_burn_the_state(monkeypatch, fake_redis):
    _deploy(monkeypatch, SAME_ORIGIN)
    state, nonce = gmail_oauth.new_connect_state("user-1", flow="personal")
    assert await gmail_oauth.consume_connect_state(state, browser_nonce="wrong") is None
    assert await gmail_oauth.consume_connect_state(state, browser_nonce=nonce) is not None


async def test_states_without_an_id_are_refused(monkeypatch, fake_redis):
    # States minted before this change have no `jti`; they expire within 15
    # minutes anyway, so refusing them only asks for one retry.
    _deploy(monkeypatch, CROSS_ORIGIN)
    import jwt
    from datetime import datetime, timedelta

    legacy = jwt.encode(
        {"sub": "user-1", "scope": "gmail_connect", "flow": "personal",
         "iat": datetime.utcnow(), "exp": datetime.utcnow() + timedelta(minutes=15)},
        settings.SECRET_KEY, algorithm=gmail_oauth.STATE_ALGORITHM,
    )
    assert await gmail_oauth.consume_connect_state(legacy, browser_nonce=None) is None


async def test_store_outage_fails_closed(monkeypatch):
    _deploy(monkeypatch, CROSS_ORIGIN)
    monkeypatch.setattr(one_time, "_client", lambda: FakeAsyncRedis(fail=True))
    state, _ = gmail_oauth.new_connect_state("user-1", flow="personal")
    assert await gmail_oauth.consume_connect_state(state, browser_nonce=None) is None


def test_personal_connect_sets_the_binding_cookie(client, monkeypatch):
    from app.core.dependencies import get_current_user
    from app.models.user import User

    _deploy(monkeypatch, SAME_ORIGIN)
    user = User(email="rep@beacon.li", name="Rep", google_id="g", role="sdr")

    async def _me():
        return user

    client.app.dependency_overrides[get_current_user] = _me
    try:
        resp = client.get("/api/v1/personal-email-sync/connect")
    finally:
        client.app.dependency_overrides.pop(get_current_user, None)
    assert resp.status_code == 200
    assert "accounts.google.com" in resp.json()["url"]
    cookie = resp.headers["set-cookie"].lower()
    assert gmail_oauth.CONNECT_COOKIE in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "path=/api/v1/settings/email-sync/google/callback" in cookie


def test_settings_callback_rejects_a_replayed_state(client, monkeypatch, fake_redis):
    import asyncio
    from unittest.mock import AsyncMock

    _deploy(monkeypatch, CROSS_ORIGIN)
    exchange = AsyncMock()
    monkeypatch.setattr("app.api.v1.endpoints.settings.exchange_gmail_code", exchange)
    state, _ = gmail_oauth.new_connect_state("00000000-0000-0000-0000-000000000001", flow="personal")
    # The first (legitimate) callback already used it.
    assert asyncio.run(gmail_oauth.consume_connect_state(state, browser_nonce=None))
    resp = client.get(
        "/api/v1/settings/email-sync/google/callback",
        params={"code": "c", "state": state},
        follow_redirects=False,
    )
    assert resp.headers["location"].endswith("/settings?gmail=error")
    exchange.assert_not_awaited()
