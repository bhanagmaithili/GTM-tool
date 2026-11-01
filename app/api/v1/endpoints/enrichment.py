from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.core.dependencies import CurrentUser

router = APIRouter(prefix="/enrichment", tags=["enrichment"])


@router.post("/company/{company_id}")
async def trigger_company_enrichment(company_id: UUID, current_user: CurrentUser) -> dict:
    """RETIRED: research comes from the agents now. Kept as an explicit 410 so a stale client gets a clear signal."""
    raise HTTPException(status_code=410, detail="Company enrichment moved to the agents: Sourcing 1 finds and qualifies accounts, and Prospecting 1 finds their people.")


@router.get("/task/{task_id}")
async def get_task_status(task_id: str, current_user: CurrentUser) -> dict:
    """Poll Celery task status."""
    from app.celery_app import celery_app

    result = celery_app.AsyncResult(task_id)

    return {
        "task_id": task_id,
        "status": result.status,
        "result": result.result if result.ready() else None,
    }
