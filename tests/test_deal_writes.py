"""Deal write paths: bulk update, PUT/PATCH merge semantics, stage moves.

Pure-logic tests: the session is a stub and the DB-touching helpers are
monkeypatched, so these run without Postgres.
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.api.v1.endpoints import deals
from app.models.deal import Deal


def _deal(**overrides) -> Deal:
    base = dict(
        id=uuid4(),
        name="Acme",
        pipeline_type="deal",
        stage="demo_scheduled",
        company_id=uuid4(),
        qualification=None,
        tags=[],
        use_case=[],
        created_at=datetime(2026, 10, 1),
        updated_at=datetime(2026, 10, 1),
    )
    base.update(overrides)
    return Deal(**base)


def _user(**overrides):
    base = dict(id=uuid4(), name="Rep", email="rep@beacon.li", role="ae", is_admin=False)
    base.update(overrides)
    return SimpleNamespace(**base)


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return iter(self._rows)


def _session(rows=()):
    session = MagicMock()
    session.execute = AsyncMock(return_value=_Scalars(list(rows)))
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    return session


@pytest.fixture
def published(monkeypatch):
    events: list[tuple] = []
    monkeypatch.setattr(
        deals.broadcaster,
        "publish_deal_change",
        lambda kind, deal_id, stage=None: events.append((kind, deal_id, stage)),
    )
    return events


@pytest.fixture
def no_side_effects(monkeypatch):
    """Stub the audit helpers so a test only sees the endpoint's own logic."""
    monkeypatch.setattr(deals, "record_deal_stage_milestone", AsyncMock())
    monkeypatch.setattr(deals, "record_stage_transition", AsyncMock())

    async def fake_update(self, obj, data):
        for key, value in data.items():
            setattr(obj, key, value)
        return obj

    monkeypatch.setattr(deals.DealRepository, "update", fake_update)


# ── B1: bulk update ──────────────────────────────────────────────────────────


async def test_bulk_update_returns_count_and_broadcasts_each_deal(published, no_side_effects):
    first, second = _deal(), _deal()
    session = _session([first, second])
    payload = deals.BulkDealUpdate(deal_ids=[first.id, second.id], add_tags=["hot"])

    result = await deals.bulk_update_deals(payload, session, _user())

    assert result == {"updated": 2}
    assert first.tags == ["hot"] and second.tags == ["hot"]
    assert [event[1] for event in published] == [str(first.id), str(second.id)]
    assert all(event[0] == "deal.updated" for event in published)
    session.commit.assert_awaited()


async def test_bulk_update_skips_unchanged_deals_in_count_and_broadcast(published, no_side_effects):
    tagged = _deal(tags=["hot"])
    untagged = _deal()
    session = _session([tagged, untagged])
    payload = deals.BulkDealUpdate(deal_ids=[tagged.id, untagged.id], add_tags=["hot"])

    result = await deals.bulk_update_deals(payload, session, _user())

    # The already-tagged deal gets no write, so it is neither counted nor
    # broadcast (every broadcast makes every open Pipeline tab refetch).
    assert result == {"updated": 1}
    assert [event[1] for event in published] == [str(untagged.id)]
