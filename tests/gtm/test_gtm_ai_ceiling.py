"""A ceiling on everyone's AI spend together (AI_WORKSPACE_LIMIT_USD), enforced where a feature starts and again on every
model request."""
from __future__ import annotations

from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from gtm.platform import ai
from tests.gtm.factories import bearer, make_account, make_user, token_for


def _limit(monkeypatch, value):
    monkeypatch.setattr(ai, "get_settings", lambda: SimpleNamespace(ai_workspace_limit_usd=value))


async def _spend(db_session, dollars: str, user=None):
    ai.log_spend(db_session, user_id=user, feature="zippy.research.account", service="treg:test", cost=Decimal(dollars), latency_ms=None, outcome="ok")
    await db_session.flush()


async def test_the_ceiling_counts_everyones_spend_and_stops_new_work_a_little_short(db_session, monkeypatch):
    rae, sam = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    await _spend(db_session, "2.00", rae)
    await _spend(db_session, "2.70", sam)
    await _spend(db_session, "0.10")  # the system's own spend counts too

    _limit(monkeypatch, None)
    assert await ai.workspace_blocked(db_session) is None  # no ceiling set
    _limit(monkeypatch, 6.0)
    assert await ai.workspace_blocked(db_session) is None  # $4.80 of $6.00
    _limit(monkeypatch, 5.0)
    reason = await ai.workspace_blocked(db_session)
    assert reason and "$5.00 AI budget" in reason and "$4.80 spent" in reason  # within the 25-cent reserve
    assert await ai.workspace_blocked(db_session, Decimal(0)) is None  # a request already under way may still finish


async def test_research_is_refused_for_everyone_once_the_ceiling_is_spent(api, db_session, monkeypatch):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Capped Co", assigned_to_id=rep)
    await _spend(db_session, "4.90")
    _limit(monkeypatch, 5.0)

    refused = await api.post(f"/api/v2/accounts/{account}/research", headers=bearer(token_for(rep)))
    assert refused.status_code == 403 and "AI budget for the month" in refused.text

    _limit(monkeypatch, 50.0)
    assert (await api.post(f"/api/v2/accounts/{account}/research", headers=bearer(token_for(rep)))).status_code == 202


async def test_no_model_request_leaves_once_the_ceiling_is_spent(db_session, monkeypatch):
    @asynccontextmanager
    async def session():
        yield db_session

    monkeypatch.setattr(ai, "get_session_factory", lambda: session)
    call = httpx.Request("POST", "https://api.anthropic.com/v1/messages?beta=true")
    other = httpx.Request("GET", "https://api.anthropic.com/v1/models")
    await _spend(db_session, "5.00")

    _limit(monkeypatch, None)
    await ai.refuse_over_budget(call)  # no ceiling
    _limit(monkeypatch, 5.0)
    with pytest.raises(ai.AiBudgetReached):
        await ai.refuse_over_budget(call)
    await ai.refuse_over_budget(other)  # only model requests are held back
    _limit(monkeypatch, 9.0)
    await ai.refuse_over_budget(call)
