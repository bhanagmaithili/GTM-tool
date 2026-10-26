"""Google sign-in hardening (S5 a/b, plus S1 at the callback).

* /auth/google/login sets a random OAuth `state`, mirrored in an HttpOnly
  SameSite=Lax cookie; the callback refuses a missing or mismatched state
  before talking to Google (login CSRF).
* The callback no longer puts the JWT in `?token=`: it stores it under a
  one-time code (Redis, ~60 s, single use, bound to the same browser cookie)
  and redirects to /auth/callback#code=…; POST /auth/exchange swaps the code.

Redis is replaced by an in-memory fake; the DB session by a stub.
"""
from __future__ import annotations

from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest

from app.api.v1.endpoints import auth as auth_endpoints
from app.config import settings
from app.core import one_time
from app.database import get_session
from app.models.user import User
from app.services import auth as auth_service

from tests.redis_fakes import FakeAsyncRedis

STATE_COOKIE = "beacon_login_state"


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeAsyncRedis()
    monkeypatch.setattr(one_time, "_client", lambda: fake)
    return fake


@pytest.fixture
def google_configured(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "client-id")
    # Plain http: the test client talks to http://testserver and, like a
    # browser, never sends a Secure cookie over http. The Secure flag itself is
    # covered by test_state_cookie_is_secure_on_https.
    monkeypatch.setattr(settings, "GOOGLE_REDIRECT_URI", "http://crm.example.invalid/api/v1/auth/google/callback")
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://crm.example.invalid")


class _Session:
    def __init__(self, user: User | None):
        self.user = user

    async def execute(self, _stmt):
        user = self.user

        class _Result:
            def scalar_one_or_none(self):
                return user

            def scalar_one(self):
                return 1

        return _Result()

    def add(self, obj):
        return None

    async def commit(self):
        return None

    async def refresh(self, obj):
        return None


@pytest.fixture
def signed_in_user(client):
    user = User(id=uuid4(), email="rep@beacon.li", name="Rep", google_id="g-rep", role="sdr", is_active=True)

    async def _override():
        yield _Session(user)

    client.app.dependency_overrides[get_session] = _override
    yield user
    client.app.dependency_overrides.pop(get_session, None)


def _google_returns(monkeypatch, email="rep@beacon.li", google_id="g-rep"):
    mock = AsyncMock(return_value={"google_id": google_id, "email": email, "name": "Rep", "avatar_url": None})
    monkeypatch.setattr(auth_endpoints, "exchange_google_code", mock)
    return mock


def _start_login(client) -> str:
    resp = client.get("/api/v1/auth/google/login", follow_redirects=False)
    assert resp.status_code in (302, 307)
    return parse_qs(urlparse(resp.headers["location"]).query)["state"][0]


# ── /auth/google/login ───────────────────────────────────────────────────────

def test_login_sets_state_param_and_matching_httponly_cookie(client, google_configured):
    resp = client.get("/api/v1/auth/google/login", follow_redirects=False)
    state = parse_qs(urlparse(resp.headers["location"]).query)["state"][0]
    assert len(state) >= 32
    cookie = resp.headers["set-cookie"]
    assert f"{STATE_COOKIE}={state}" in cookie
    lowered = cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "path=/api/v1/auth" in lowered


def test_state_cookie_is_secure_on_https(client, google_configured, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_REDIRECT_URI", "https://crm.example.invalid/api/v1/auth/google/callback")
    resp = client.get("/api/v1/auth/google/login", follow_redirects=False)
    assert "secure" in resp.headers["set-cookie"].lower()


def test_each_login_gets_a_fresh_state(client, google_configured):
    assert _start_login(client) != _start_login(client)


# ── /auth/google/callback ────────────────────────────────────────────────────

@pytest.mark.parametrize("cookie_state,query_state", [(None, "abc"), ("abc", None), ("abc", "xyz"), (None, None)])
def test_callback_rejects_missing_or_mismatched_state_before_calling_google(
    client, google_configured, monkeypatch, cookie_state, query_state
):
    google = _google_returns(monkeypatch)
    client.cookies.clear()
    if cookie_state:
        client.cookies.set(STATE_COOKIE, cookie_state, path="/api/v1/auth")
    params = {"code": "google-code"}
    if query_state:
        params["state"] = query_state
    resp = client.get("/api/v1/auth/google/callback", params=params, follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=login_expired"
    google.assert_not_awaited()


def test_callback_hands_over_a_one_time_code_not_the_jwt(client, google_configured, monkeypatch, fake_redis, signed_in_user):
    _google_returns(monkeypatch)
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    location = resp.headers["location"]
    assert location.startswith("https://crm.example.invalid/auth/callback#code=")
    assert "token=" not in location
    assert "?" not in location  # nothing for nginx/ingress to log
    code = location.split("#code=", 1)[1]
    assert len(code) >= 32
    (key, ttl), = fake_redis.ttl.items()
    assert code not in key  # stored under a digest of the code
    assert ttl == 60


def test_cancelled_consent_goes_back_to_login(client, google_configured, monkeypatch):
    google = _google_returns(monkeypatch)
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"error": "access_denied", "state": state},
                      follow_redirects=False)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=google_failed"
    google.assert_not_awaited()


def test_google_exchange_failure_redirects_instead_of_json(client, google_configured, monkeypatch):
    monkeypatch.setattr(auth_endpoints, "exchange_google_code", AsyncMock(side_effect=RuntimeError("boom")))
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=google_failed"


def test_deactivated_user_is_redirected_not_shown_json(client, google_configured, monkeypatch, fake_redis, signed_in_user):
    signed_in_user.is_active = False
    _google_returns(monkeypatch)
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=account_disabled"
    assert fake_redis.store == {}


def test_production_rejects_foreign_domain_at_the_callback(client, google_configured, monkeypatch, fake_redis):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOWED_EMAIL_DOMAINS", "")
    _google_returns(monkeypatch, email="stranger@gmail.com", google_id="g-stranger")
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=domain_not_allowed"
    assert fake_redis.store == {}


def test_redis_outage_is_a_clear_login_error(client, google_configured, monkeypatch, signed_in_user):
    monkeypatch.setattr(one_time, "_client", lambda: FakeAsyncRedis(fail=True))
    _google_returns(monkeypatch)
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert resp.headers["location"] == "https://crm.example.invalid/login?error=signin_unavailable"


# ── POST /auth/exchange ──────────────────────────────────────────────────────

def _sign_in_and_get_code(client, monkeypatch) -> str:
    _google_returns(monkeypatch)
    state = _start_login(client)
    resp = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    return resp.headers["location"].split("#code=", 1)[1]


def test_exchange_returns_the_jwt_once(client, google_configured, monkeypatch, fake_redis, signed_in_user):
    code = _sign_in_and_get_code(client, monkeypatch)
    first = client.post("/api/v1/auth/exchange", json={"code": code})
    assert first.status_code == 200
    payload = auth_service.decode_access_token(first.json()["token"])
    assert payload and payload["sub"] == str(signed_in_user.id)
    # The state cookie is cleared once it has done its job.
    assert STATE_COOKIE in first.headers.get("set-cookie", "")
    assert client.post("/api/v1/auth/exchange", json={"code": code}).status_code == 401


def test_exchange_requires_the_browser_that_started_the_login(
    client, google_configured, monkeypatch, fake_redis, signed_in_user
):
    code = _sign_in_and_get_code(client, monkeypatch)
    client.cookies.clear()
    client.cookies.set(STATE_COOKIE, "someone-elses-state", path="/api/v1/auth")
    assert client.post("/api/v1/auth/exchange", json={"code": code}).status_code == 401
    # ...and the attempt burned the code.
    assert fake_redis.store == {}


def test_exchange_rejects_unknown_codes(client, fake_redis):
    client.cookies.set(STATE_COOKIE, "whatever", path="/api/v1/auth")
    assert client.post("/api/v1/auth/exchange", json={"code": "not-a-real-code"}).status_code == 401


def test_exchange_reports_an_unavailable_store_as_503(client, monkeypatch):
    monkeypatch.setattr(one_time, "_client", lambda: FakeAsyncRedis(fail=True))
    client.cookies.set(STATE_COOKIE, "whatever", path="/api/v1/auth")
    assert client.post("/api/v1/auth/exchange", json={"code": "x" * 43}).status_code == 503


async def test_code_expiry_is_short_and_single_use(fake_redis):
    code = await auth_service.issue_login_code("jwt-value", browser_state="state-1")
    assert list(fake_redis.ttl.values()) == [auth_service.LOGIN_CODE_TTL_SECONDS] == [60]
    assert await auth_service.redeem_login_code(code, browser_state="state-1") == "jwt-value"
    assert await auth_service.redeem_login_code(code, browser_state="state-1") is None


def test_old_token_query_param_is_gone_from_the_service_docs():
    assert "?token=" not in (auth_service.__doc__ or "")


def test_callback_route_still_public(client):
    # The callback is hit by Google's redirect, never with our Authorization header.
    resp = client.get("/api/v1/auth/google/callback", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"].endswith("/login?error=login_expired")
