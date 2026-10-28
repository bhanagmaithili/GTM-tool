"""Webhook replies acknowledge and nothing more.

Until every provider's secret is configured these endpoints accept anyone, so
a reply carrying meeting/deal/contact ids (or Aircall's webhook token, which
is now the verification secret) handed internal data to arbitrary callers.

Pure-logic tests: the request, session and sync calls are stubbed.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.api.v1.endpoints import webhooks


class _Request:
    def __init__(self, payload):
        self._payload = payload
        self.headers = {}
        self.query_params = {}

    async def json(self):
        return self._payload


async def test_tldv_reply_carries_no_internal_ids(monkeypatch):
    monkeypatch.setattr(webhooks.settings, "TLDV_WEBHOOK_SECRET", "")
    monkeypatch.setattr(webhooks.settings, "REQUIRE_WEBHOOK_SECRETS", False)
    monkeypatch.setattr(
        webhooks,
        "sync_tldv_meeting",
        AsyncMock(return_value={"meeting_id": "m-1", "deal_id": "d-1", "company_id": "c-1", "contact_ids": ["x"]}),
    )

    reply = await webhooks.tldv_webhook(_Request({"event": "MeetingReady", "data": {"id": "tl-1"}}), SimpleNamespace())

    assert reply == {"status": "ok", "event": "MeetingReady"}


async def test_tldv_ignored_event_does_not_echo_the_meeting_id(monkeypatch):
    monkeypatch.setattr(webhooks.settings, "TLDV_WEBHOOK_SECRET", "")
    monkeypatch.setattr(webhooks.settings, "REQUIRE_WEBHOOK_SECRETS", False)

    reply = await webhooks.tldv_webhook(_Request({"event": "Other", "data": {"id": "tl-1"}}), SimpleNamespace())

    assert reply == {"status": "ignored", "event": "Other"}

