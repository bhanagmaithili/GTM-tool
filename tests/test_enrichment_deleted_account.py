"""Enrichment is not queued for a soft-deleted account (paid Apollo/Hunter calls
on an account nobody can see)."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

import app.tasks.enrichment as enrichment_tasks
from app.api.v1.endpoints import enrichment
from app.core.exceptions import NotFoundError
from app.models.company import Company


async def test_deleted_account_is_not_enriched(monkeypatch):
    company = Company(id=uuid4(), name="Gone", domain="gone.com", deleted_at=datetime(2026, 10, 1))
    monkeypatch.setattr(enrichment.CompanyRepository, "get_or_raise", AsyncMock(return_value=company))
    delay = MagicMock()
    monkeypatch.setattr(enrichment_tasks.enrich_company_task, "delay", delay)

    with pytest.raises(NotFoundError):
        await enrichment.trigger_company_enrichment(company.id, SimpleNamespace(), SimpleNamespace())
    delay.assert_not_called()


async def test_live_account_is_queued(monkeypatch):
    company = Company(id=uuid4(), name="Acme", domain="acme.com")
    monkeypatch.setattr(enrichment.CompanyRepository, "get_or_raise", AsyncMock(return_value=company))
    delay = MagicMock(return_value=SimpleNamespace(id="task-1"))
    monkeypatch.setattr(enrichment_tasks.enrich_company_task, "delay", delay)

    requester = uuid4()
    result = await enrichment.trigger_company_enrichment(company.id, SimpleNamespace(), SimpleNamespace(id=requester))

    assert result["task_id"] == "task-1"
    # The worker credits the enrichment to whoever asked for it, as the request itself would be.
    delay.assert_called_once_with(str(company.id), requested_by=str(requester))
