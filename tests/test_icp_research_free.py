"""Single-account research can run the credit-free path (no Apollo or Hunter calls)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import app.tasks.enrichment as enrichment_tasks
from app.api.v1.endpoints import account_sourcing
from app.models.company import Company


async def _research(monkeypatch, *, free: bool):
    company = Company(id=uuid4(), name="Acme", domain="acme.com")
    session = SimpleNamespace(get=AsyncMock(return_value=company))
    monkeypatch.setattr(account_sourcing, "can_see_company", lambda *_: True)
    monkeypatch.setattr(account_sourcing, "authorize_company_edit", lambda *_: None)
    full, cheap = MagicMock(return_value=SimpleNamespace(id="full")), MagicMock(return_value=SimpleNamespace(id="free"))
    monkeypatch.setattr(enrichment_tasks.icp_research_single_task, "delay", full)
    monkeypatch.setattr(enrichment_tasks.icp_research_free_task, "delay", cheap)
    user = SimpleNamespace(id=uuid4())
    result = await account_sourcing.icp_research_company(company.id, user, session, free=free)
    return result, full, cheap, (str(company.id), user)


async def test_free_research_skips_the_paid_pipeline(monkeypatch):
    result, full, cheap, _ = await _research(monkeypatch, free=True)

    assert result["task_id"] == "free"
    cheap.assert_called_once()
    full.assert_not_called()


async def test_queued_research_is_credited_to_whoever_asked_for_it(monkeypatch):
    for free in (True, False):
        _, full, cheap, (company_id, user) = await _research(monkeypatch, free=free)

        # The worker names them in record history, which the sales plan's "accounts researched" counts.
        (cheap if free else full).assert_called_once_with(company_id, requested_by=str(user.id))


async def test_research_defaults_to_the_full_pipeline(monkeypatch):
    result, full, cheap, _ = await _research(monkeypatch, free=False)

    assert result["task_id"] == "full"
    full.assert_called_once()
    cheap.assert_not_called()
