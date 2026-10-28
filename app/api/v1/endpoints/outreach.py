"""The Instantly campaigns a sequence step can hand people to (Settings and the sequence builder pick from these).

Everything else outreach did here (AI sequences per prospect, launching one Instantly campaign per prospect or per
account) was retired when sequences were rebuilt (gtm.modules.sequences, 2026-10-28).
"""
import logging

from fastapi import APIRouter

from app.clients.instantly import InstantlyClient
from app.core.dependencies import CurrentUser

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/outreach", tags=["outreach"])


@router.get("/instantly/campaigns")
async def list_instantly_campaigns(_user: CurrentUser):
    """A slim {id, name, status} list. On any Instantly error, an empty list rather than a 500, so the picker degrades."""
    try:
        campaigns = await InstantlyClient().list_campaigns(limit=100)
    except Exception:
        logger.exception("list_instantly_campaigns: failed to fetch Instantly campaigns")
        return {"campaigns": []}
    slim = []
    for c in campaigns or []:
        cid = c.get("id") or c.get("campaign_id")
        if cid:
            slim.append({"id": str(cid), "name": c.get("name") or c.get("campaign_name") or str(cid), "status": c.get("status")})
    return {"campaigns": slim}
