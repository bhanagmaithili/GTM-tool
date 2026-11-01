"""Saving an account or a file spends nothing: research and contacts come from the agents."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

import app.tasks.enrichment as enrichment_tasks
from app.api.v1.endpoints import account_sourcing
from app.models.sourcing_batch import SourcingBatch


@pytest.mark.parametrize(
    "call",
    [
        lambda: account_sourcing.re_enrich_company(uuid4(), SimpleNamespace(id=uuid4())),
        lambda: account_sourcing.icp_research_company(uuid4(), SimpleNamespace(id=uuid4())),
        lambda: account_sourcing.bulk_icp_research_companies(),
        lambda: account_sourcing.bulk_enrich_companies(),
    ],
)
async def test_the_research_routes_refuse(call, monkeypatch):
    for task in (enrichment_tasks.icp_research_single_task, enrichment_tasks.icp_research_free_task):
        monkeypatch.setattr(task, "delay", MagicMock(side_effect=AssertionError("Nothing may be queued.")))

    with pytest.raises(HTTPException) as refused:
        await call()

    assert refused.value.status_code == 410


async def test_a_saved_batch_finishes_without_queueing_research(monkeypatch):
    monkeypatch.setattr(enrichment_tasks.icp_research_batch_task, "delay", MagicMock(side_effect=AssertionError("Nothing may be queued.")))
    batch = SourcingBatch(id=uuid4(), filename="file.csv", status="pending", total_rows=3, processed_rows=1, meta={"requires_confirmation": True})
    session = SimpleNamespace(add=MagicMock(), commit=AsyncMock())

    await account_sourcing._finish_batch(session, batch)

    assert batch.status == "completed" and batch.processed_rows == 3
    assert batch.meta["requires_confirmation"] is False and batch.meta["progress_message"] == "Saved"
    session.commit.assert_awaited_once()


def test_a_file_with_non_target_verdicts_no_longer_waits_for_a_go_ahead():
    rows = [
        {"company name": "Acme", "domain": "acme.example", "classification": "Non-Target", "category": "HRIS", "overview": "Payroll"},
        {"company name": "Bolt", "domain": "bolt.example", "classification": "Target", "category": "ERP", "overview": "ERP"},
    ]

    assert account_sourcing._build_upload_verdict_summary(rows)["requires_confirmation"] is False
