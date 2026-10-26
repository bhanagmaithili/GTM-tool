"""Refresh signals stores published_at as a naive UTC datetime (B7).

The news client hands back published_at as an ISO string; inserting a str
into a TIMESTAMP column made asyncpg raise, so "Refresh signals" 500'd as soon
as any new article came back.
"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

import app.clients.news as news
from app.api.v1.endpoints import signals
from app.models.signal import Signal, SignalCreate


@pytest.mark.parametrize("raw, expected", [
    ("2026-10-20T13:00:00+05:30", datetime(2026, 10, 20, 7, 30)),
    ("2026-10-20T13:00:00", datetime(2026, 10, 20, 13, 0)),
    ("Mon, 20 Oct 2026 13:00:00 GMT", datetime(2026, 10, 20, 13, 0)),
    ("not a date", None),
    ("", None),
    (None, None),
])
def test_published_at_is_parsed_to_naive_utc(raw, expected):
    assert signals._published_at(raw) == expected


async def test_refresh_stores_datetimes_and_drops_unsafe_links(monkeypatch):
    company = SimpleNamespace(id=uuid4(), name="Acme", domain="acme.com", deleted_at=None)
    monkeypatch.setattr(signals.CompanyRepository, "get_or_raise", AsyncMock(return_value=company))
    monkeypatch.setattr(signals.SignalRepository, "exists_by_title", AsyncMock(return_value=False))

    class FakeNews:
        async def get_company_signals(self, name, domain):
            return {"funding_signals": [
                {"title": "Acme raises", "url": "javascript:alert(1)", "published_at": "2026-10-20T13:00:00+00:00"},
            ]}

    monkeypatch.setattr(news, "NewsClient", FakeNews)
    session = MagicMock()
    session.commit = AsyncMock()
    added = []
    session.add = added.append

    result = await signals.refresh_company_signals(company.id, session, SimpleNamespace())

    assert result["signals_created"] == 1
    (signal,) = added
    assert isinstance(signal, Signal)
    assert signal.published_at == datetime(2026, 10, 20, 13, 0)
    assert signal.url is None


async def test_manual_signal_normalises_published_at_and_rejects_unsafe_url(monkeypatch):
    created = AsyncMock(side_effect=lambda data: data)
    monkeypatch.setattr(signals.SignalRepository, "create", created)
    payload = SignalCreate(
        company_id=uuid4(), signal_type="news", source="manual", title="x",
        url="https://news.example/x", published_at="2026-10-20T13:00:00+05:30",
    )

    data = await signals.create_signal(payload, SimpleNamespace(), SimpleNamespace())

    assert data["published_at"] == datetime(2026, 10, 20, 7, 30)
    with pytest.raises(signals.ValidationError):
        await signals.create_signal(payload.model_copy(update={"url": "javascript:alert(1)"}), SimpleNamespace(), SimpleNamespace())
