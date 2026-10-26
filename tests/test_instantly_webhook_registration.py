"""InstantlyClient.ensure_webhook registers the secret header (S3).

Instantly v2 webhooks accept a `headers` object that is sent with every
delivery (`additionalProperties: false` — the old add_header/header_value
fields are rejected). With INSTANTLY_WEBHOOK_SECRET set, every webhook for our
URL must carry X-Beacon-Webhook-Secret, including ones registered before the
secret existed.
"""
from __future__ import annotations

import pytest

from app.clients import instantly as instantly_module
from app.clients.instantly import InstantlyClient
from app.config import settings

URL = "https://crm.example.invalid/api/v1/webhooks/instantly"
SECRET = "instantly-shared-secret"


class _RecordingClient(InstantlyClient):
    def __init__(self, pages: list[dict]):
        self.api_key = "test"
        self.is_mock = False
        self._pages = pages
        self.calls: list[tuple[str, str, dict | None, dict | None]] = []

    async def _request(self, method, path, *, json=None, params=None, timeout=30):
        self.calls.append((method, path, json, params))
        if method == "GET" and path == "/webhooks":
            cursor = (params or {}).get("starting_after")
            index = 0 if cursor is None else int(cursor)
            return self._pages[index]
        if method == "POST":
            return {"id": f"new-{json['event_type']}", **json}
        if method == "PATCH":
            return {"id": path.rsplit("/", 1)[-1], **json}
        return None

    def posts(self):
        return [call for call in self.calls if call[0] == "POST"]

    def patches(self):
        return [call for call in self.calls if call[0] == "PATCH"]


@pytest.fixture(autouse=True)
def _fresh_memo(monkeypatch):
    monkeypatch.setattr(instantly_module, "_webhook_headers_synced", set())


async def test_without_secret_registers_missing_events_without_headers(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", "")
    client = _RecordingClient([{"items": []}])
    await client.ensure_webhook(URL, ["email_sent", "reply_received"])
    posts = client.posts()
    assert [p[2]["event_type"] for p in posts] == ["email_sent", "reply_received"]
    for _, _, body, _ in posts:
        assert "headers" not in body
        assert "add_header" not in body and "header_value" not in body
    assert client.patches() == []


async def test_with_secret_new_webhooks_carry_the_header(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", SECRET)
    client = _RecordingClient([{"items": []}])
    await client.ensure_webhook(URL, ["email_sent"])
    (_, _, body, _), = client.posts()
    assert body["headers"] == {"X-Beacon-Webhook-Secret": SECRET}
    assert "add_header" not in body and "header_value" not in body


async def test_existing_webhooks_without_the_header_are_patched_in_place(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", SECRET)
    client = _RecordingClient([{"items": [
        {"id": "h1", "target_hook_url": URL, "event_type": "email_sent", "headers": None},
        {"id": "h2", "target_hook_url": URL, "event_type": "reply_received",
         "headers": {"Authorization": "Basic abc"}},
        {"id": "h3", "target_hook_url": URL, "event_type": "email_bounced",
         "headers": {"x-beacon-webhook-secret": SECRET}},
        {"id": "other", "target_hook_url": "https://elsewhere.invalid/hook", "event_type": "email_sent"},
    ]}])
    await client.ensure_webhook(URL, ["email_sent", "reply_received", "email_bounced"])

    patched = {path.rsplit("/", 1)[-1]: body for _, path, body, _ in client.patches()}
    assert set(patched) == {"h1", "h2"}  # h3 already right, "other" is not ours
    assert patched["h1"] == {"headers": {"X-Beacon-Webhook-Secret": SECRET}}
    # Other headers on the hook are preserved.
    assert patched["h2"] == {"headers": {"Authorization": "Basic abc", "X-Beacon-Webhook-Secret": SECRET}}
    assert client.posts() == []  # every event type is already registered


async def test_patch_is_not_repeated_on_every_call(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", SECRET)
    pages = [{"items": [{"id": "h1", "target_hook_url": URL, "event_type": "email_sent"}]}]
    client = _RecordingClient(pages)
    await client.ensure_webhook(URL, ["email_sent"])
    await client.ensure_webhook(URL, ["email_sent"])
    assert len(client.patches()) == 1


async def test_a_failed_patch_does_not_block_registering_missing_events(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", SECRET)

    class _PatchFails(_RecordingClient):
        async def _request(self, method, path, *, json=None, params=None, timeout=30):
            if method == "PATCH":
                self.calls.append((method, path, json, params))
                raise instantly_module.InstantlyError(429, "rate limited")
            return await super()._request(method, path, json=json, params=params, timeout=timeout)

    client = _PatchFails([{"items": [{"id": "h1", "target_hook_url": URL, "event_type": "email_sent"}]}])
    await client.ensure_webhook(URL, ["email_sent", "reply_received"])
    assert [p[2]["event_type"] for p in client.posts()] == ["reply_received"]
    # Not memoised after a failure: the next call tries the PATCH again.
    await client.ensure_webhook(URL, ["email_sent"])
    assert len(client.patches()) == 2


async def test_listing_follows_pagination(monkeypatch):
    monkeypatch.setattr(settings, "INSTANTLY_WEBHOOK_SECRET", "")
    client = _RecordingClient([
        {"items": [{"id": "h1", "target_hook_url": URL, "event_type": "email_sent"}], "next_starting_after": "1"},
        {"items": [{"id": "h2", "target_hook_url": URL, "event_type": "reply_received"}]},
    ])
    await client.ensure_webhook(URL, ["email_sent", "reply_received"])
    assert client.posts() == []  # both found across the two pages
