from uuid import UUID

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.core.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/enrichment", tags=["enrichment"])


@router.post("/company/{company_id}")
async def trigger_company_enrichment(company_id: UUID, current_user: CurrentUser) -> dict:
    """RETIRED: research comes from the agents now. Kept as an explicit 410 so a stale client gets a clear signal."""
    raise HTTPException(status_code=410, detail="Company enrichment moved to the agents: Sourcing 1 finds and qualifies accounts, and Prospecting 1 finds their people.")


@router.post("/apollo-phone/{token}")
async def apollo_phone_webhook(token: str, session: DBSession, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """Where Apollo posts the mobile numbers it was asked to look up. No one signs in: the address carries a secret, checked in constant time. A repeat or a late one is harmless."""
    from gtm.modules.enrichment import phone_reveals, providers
    from gtm.platform.types import utc_now_naive

    if not providers.webhook_ok(token):
        raise HTTPException(status_code=401, detail="Not recognised.")
    handled = await phone_reveals.receive_phone(session, body, utc_now_naive())
    await session.commit()
    return {"ok": True, "handled": handled}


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
