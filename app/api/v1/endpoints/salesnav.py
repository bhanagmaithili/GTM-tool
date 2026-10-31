"""The routes the Watchtower extension and Signado call, under /api/v1 because those are the named contract. The work lives in gtm.modules.watchtower."""
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, status

from app.core.dependencies import CurrentUser, DBSession
from app.services.notifications import create_notification
from gtm.modules.notifications import events as notification_events
from gtm.modules.watchtower import config, queue, signado, signals
from gtm.modules.watchtower.schemas import CalibrationBody, ExtensionConfig, QueueAck, SignalsBody, SignalsResult, WatchQueue
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["salesnav"])


@router.get("/salesnav/config", response_model=ExtensionConfig)
async def salesnav_config(session: DBSession, user: CurrentUser, x_beacon_client: str | None = Header(default=None)) -> ExtensionConfig:
    """What the caller's extension may do. Saves stay off until someone has reviewed their calibration."""
    return await config.config_for(session, user.id, x_beacon_client, utc_now_naive())


@router.get("/salesnav/watch-queue", response_model=WatchQueue)
async def salesnav_watch_queue(session: DBSession, user: CurrentUser, limit: int | None = Query(default=None, ge=1, le=100)) -> WatchQueue:
    """The caller's next people to save, never more than what's left of their cap."""
    return WatchQueue(items=await queue.next_items(session, user.id, limit, utc_now_naive()))


@router.post("/salesnav/watch-queue/ack", status_code=status.HTTP_204_NO_CONTENT)
async def salesnav_watch_queue_ack(body: QueueAck, session: DBSession, user: CurrentUser) -> None:
    await queue.acknowledge(session, user.id, body.queue_id, body.status, body.detail, utc_now_naive())


@router.post("/salesnav/signals", response_model=SignalsResult)
async def salesnav_signals(body: SignalsBody, session: DBSession, user: CurrentUser, x_beacon_client: str | None = Header(default=None)) -> SignalsResult:
    """What the caller's extension read from their Sales Navigator alerts."""
    return await signals.take_in(session, user.id, body, x_beacon_client, utc_now_naive())


@router.post("/salesnav/calibration", status_code=status.HTTP_204_NO_CONTENT)
async def salesnav_calibration(body: CalibrationBody, session: DBSession, user: CurrentUser) -> None:
    """Kept per person, for whoever turns their saves on to review."""
    now = utc_now_naive()
    user_id: UUID = user.id
    await config.save_calibration(session, user_id, body.payload, now)
    for reviewer in await config.reviewers(session):
        await create_notification(
            session, user_id=reviewer, type="salesnav_calibration", title=f"Watchtower calibration from {user.name}", body="Review it, then turn their saves on in Settings → Agents & Workflows.",
            action_payload={"url": "/settings/agents"}, dedup_key=f"salesnav:calibration:{user_id}:{now.isoformat()}",
        )  # fmt: skip
    await notification_events.calibration(session, user.name, user_id, now)
    await session.commit()


@router.post("/signals/webhook/signado")
async def signado_webhook(session: DBSession, body: Any = Body(...), x_beacon_webhook_secret: str | None = Header(default=None)) -> dict[str, int]:
    """Leads from Signado. No user signs in here: Signado proves itself with a shared secret."""
    if not signado.authorized(x_beacon_webhook_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "The webhook secret is missing or wrong.")
    return await signado.take_in(session, body, utc_now_naive())
