"""LinkedIn lead sheet automation: intake endpoint + the list of rows that failed."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from sqlalchemy import select

from app.config import settings
from app.core.dependencies import AdminUser, DBSession
from app.models.unprocessed_lead import UnprocessedLead
from app.services.linkedin_leads import process_lead, send_lead_email

router = APIRouter(prefix="/linkedin-leads", tags=["linkedin-leads"])

_SECRET_HEADER = "x-beacon-webhook-secret"


def _check_secret(request: Request) -> None:
    import hmac

    expected = settings.LINKEDIN_LEADS_SECRET
    provided = request.headers.get(_SECRET_HEADER) or ""
    # Always fail closed: no secret configured means nobody gets in.
    if not expected or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid secret")


@router.post("")
async def receive_lead(request: Request, session: DBSession, background_tasks: BackgroundTasks) -> dict[str, Any]:
    """One sheet row in, one result out: created | duplicate | failed (+ reason)."""
    _check_secret(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=422, detail="Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Body must be a JSON object")
    result = await process_lead(session, body)
    from gtm.modules.intake import linkedin_relay

    await linkedin_relay.relay(session, body, settings.LINKEDIN_LEADS_CHANNEL)  # off by default; never changes this answer
    if result["status"] == "created":
        background_tasks.add_task(send_lead_email, result)
        return {"status": "created", "contact_id": result["contact_id"]}
    return {k: v for k, v in result.items() if k in {"status", "reason", "contact_id"}}


@router.get("/unprocessed")
async def list_unprocessed(session: DBSession, _admin: AdminUser, include_resolved: bool = False) -> list[dict[str, Any]]:
    stmt = select(UnprocessedLead).order_by(UnprocessedLead.created_at.desc()).limit(500)
    if not include_resolved:
        stmt = stmt.where(UnprocessedLead.resolved_at.is_(None))
    rows = (await session.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "reason": r.reason,
            "payload": r.payload,
            "created_at": r.created_at.isoformat(),
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
        }
        for r in rows
    ]
