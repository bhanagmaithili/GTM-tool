"""Company enrichment is retired: the route refuses and a task already queued spends nothing."""
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

import app.tasks.enrichment as enrichment_tasks
from app.api.v1.endpoints import enrichment


async def test_the_route_refuses_and_queues_nothing(monkeypatch):
    delay = MagicMock()
    monkeypatch.setattr(enrichment_tasks.enrich_company_task, "delay", delay)

    with pytest.raises(HTTPException) as refused:
        await enrichment.trigger_company_enrichment(uuid4(), object())

    assert refused.value.status_code == 410
    delay.assert_not_called()


@pytest.mark.parametrize("name", ["enrich_company_task", "re_enrich_company_task", "icp_research_batch_task", "icp_research_free_task", "icp_research_single_task"])
def test_a_queued_paid_task_does_nothing(monkeypatch, name):
    """An old task, or an open system task someone accepts, must not reach Apollo, Hunter or Claude."""
    ran = MagicMock()
    monkeypatch.setattr(enrichment_tasks, "_run_async", ran)

    result = getattr(enrichment_tasks, name).run(str(uuid4()))

    assert result["status"] == "retired"
    ran.assert_not_called()
