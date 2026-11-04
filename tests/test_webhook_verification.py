"""Inbound webhook verification (S3).

* A configured secret must be presented — X-Beacon-Webhook-Secret header,
  ?secret= query parameter, or (Aircall) the `token` Aircall puts in the body —
  and is compared in constant time.
* Unset secret: accepted with a warning (production ingestion keeps working
  until secrets are configured) unless REQUIRE_WEBHOOK_SECRETS is on.
* Aircall's reply must not reveal lookup results (contact/deal ids) to callers.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.v1.endpoints import webhooks
from app.config import settings
from app.database import get_session

SECRET = "s3cr3t-webhook-value"


def _request(headers: dict | None = None, query: str = "") -> Request:
    raw_headers = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({
        "type": "http", "method": "POST", "path": "/api/v1/webhooks/x",
        "headers": raw_headers, "query_string": query.encode(),
    })


# ── Shared helper ────────────────────────────────────────────────────────────

def test_header_secret_is_accepted():
    webhooks._verify_webhook_secret(_request({"X-Beacon-Webhook-Secret": SECRET}), SECRET, source="tldv")


def test_query_param_secret_is_accepted_for_url_only_providers():
    webhooks._verify_webhook_secret(_request(query=f"secret={SECRET}"), SECRET, source="tldv")


def test_body_token_is_accepted_when_passed():
    webhooks._verify_webhook_secret(_request(), SECRET, source="aircall", body_token=SECRET)


@pytest.mark.parametrize(
    "headers,query,body_token",
    [
        ({}, "", None),
        ({"X-Beacon-Webhook-Secret": "wrong"}, "", None),
        ({}, "secret=wrong", None),
        ({}, "", "wrong"),
        ({}, "", 12345),  # a non-string token must not crash the compare
        ({"X-Beacon-Webhook-Secret": "ünïcode"}, "", None),
    ],
)
def test_missing_or_wrong_secret_is_rejected(headers, query, body_token):
    with pytest.raises(HTTPException) as excinfo:
        webhooks._verify_webhook_secret(_request(headers, query), SECRET, source="x", body_token=body_token)
    assert excinfo.value.status_code == 401


def test_unset_secret_is_accepted_when_not_required(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_WEBHOOK_SECRETS", False)
    webhooks._verify_webhook_secret(_request(), "", source="tldv")


def test_unset_secret_is_rejected_when_required(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_WEBHOOK_SECRETS", True)
    with pytest.raises(HTTPException) as excinfo:
        webhooks._verify_webhook_secret(_request({"X-Beacon-Webhook-Secret": "anything"}), "", source="tldv")
    assert excinfo.value.status_code == 401


# ── Each route enforces its own secret ───────────────────────────────────────

@pytest.mark.parametrize(
    "path,setting",
    [
        ("/api/v1/webhooks/instantly", "INSTANTLY_WEBHOOK_SECRET"),
        ("/api/v1/webhooks/fireflies", "FIREFLIES_WEBHOOK_SECRET"),
        ("/api/v1/webhooks/tldv", "TLDV_WEBHOOK_SECRET"),
        ("/api/v1/webhooks/aircall", "AIRCALL_WEBHOOK_SECRET"),
        ("/api/v1/webhooks/rb2b", "RB2B_WEBHOOK_SECRET"),
    ],
)
def test_routes_reject_unauthenticated_calls_when_a_secret_is_set(client, monkeypatch, path, setting):
    monkeypatch.setattr(settings, setting, SECRET)
    assert client.post(path, json={"event": "x", "token": "nope"}).status_code == 401
    assert client.post(f"{path}?secret=nope", json={}).status_code == 401
    assert client.post(path, json={}, headers={"X-Beacon-Webhook-Secret": "nope"}).status_code == 401


@pytest.mark.parametrize(
    "path",
    ["/api/v1/webhooks/instantly", "/api/v1/webhooks/fireflies", "/api/v1/webhooks/tldv",
     "/api/v1/webhooks/aircall", "/api/v1/webhooks/rb2b"],
)
def test_routes_fail_closed_without_secret_when_required(client, monkeypatch, path):
    monkeypatch.setattr(settings, "REQUIRE_WEBHOOK_SECRETS", True)
    for name in ("INSTANTLY_WEBHOOK_SECRET", "FIREFLIES_WEBHOOK_SECRET", "TLDV_WEBHOOK_SECRET",
                 "AIRCALL_WEBHOOK_SECRET", "RB2B_WEBHOOK_SECRET"):
        monkeypatch.setattr(settings, name, "")
    assert client.post(path, json={}).status_code == 401


def test_aircall_rejects_a_non_json_body_without_a_500(client, monkeypatch):
    monkeypatch.setattr(settings, "AIRCALL_WEBHOOK_SECRET", SECRET)
    resp = client.post("/api/v1/webhooks/aircall", content=b"not json", headers={"Content-Type": "application/json"})
    assert resp.status_code == 401


# ── Aircall: native token, minimal reply, token never stored ─────────────────

class _FakeSession:
    def __init__(self):
        self.added: list = []

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        return None

    async def refresh(self, obj):
        return None


def test_aircall_accepts_its_body_token_and_replies_without_lookup_results(client, monkeypatch):
    monkeypatch.setattr(settings, "AIRCALL_WEBHOOK_SECRET", SECRET)
    contact = SimpleNamespace(id=uuid4(), call_status=None, call_notes=None)
    monkeypatch.setattr(webhooks, "_find_contact_by_phone", AsyncMock(return_value=contact))
    monkeypatch.setattr(webhooks, "_find_best_deal_for_contact", AsyncMock(return_value=SimpleNamespace(id=uuid4())))
    monkeypatch.setattr(webhooks, "_get_activity_by_external_id", AsyncMock(return_value=None))
    monkeypatch.setattr(webhooks, "refresh_system_tasks_for_entity", AsyncMock())
    monkeypatch.setattr(webhooks.calling_records, "for_webhook", AsyncMock(return_value=None))  # not a call the CRM started

    session = _FakeSession()

    async def _session_override():
        yield session

    client.app.dependency_overrides[get_session] = _session_override
    try:
        resp = client.post(
            "/api/v1/webhooks/aircall",
            json={"resource": "call", "event": "call.created", "token": SECRET,
                  "data": {"direction": "outbound", "raw_digits": "+15551234567"}},
        )
    finally:
        client.app.dependency_overrides.pop(get_session, None)

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    activity = next(obj for obj in session.added if type(obj).__name__ == "Activity")
    # The token is the shared secret: it must not be persisted with the payload.
    assert "token" not in (activity.event_metadata or {})
    assert SECRET not in repr(activity.event_metadata)
