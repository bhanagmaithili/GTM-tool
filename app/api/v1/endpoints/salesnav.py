"""The routes the Watchtower extension and Signado call, under /api/v1 because those are the named contract. The work lives in gtm.modules.watchtower."""
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import JSONResponse

from app.core.dependencies import CurrentUser, DBSession
from app.services.notifications import create_notification
from gtm.modules.notifications import events as notification_events
from gtm.modules.watchtower import config, queue, signado_hook, signals
from gtm.modules.watchtower.schemas import CalibrationBody, ExtensionConfig, QueueAck, SignalsBody, SignalsResult, WatchQueue
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["salesnav"])


@router.get("/salesnav/config", response_model=ExtensionConfig)
async def salesnav_config(
    session: DBSession, user: CurrentUser, x_beacon_client: str | None = Header(default=None),
    seen: bool = Query(default=False, description="Watchtower has a Sales Navigator page open. Sync stays off for a rep until one has been reported (spec 48.7)."),
) -> ExtensionConfig:  # fmt: skip
    """What the caller's extension may do. Saves stay off until someone has reviewed their calibration."""
    return await config.config_for(session, user.id, x_beacon_client, utc_now_naive(), seen=seen)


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
async def signado_webhook(request: Request, session: DBSession) -> JSONResponse:
    """Leads from Signado. No user signs in here: each call is signed (x-signado-signature, HMAC-SHA256 of the body), and kept as it came."""
    received = await signado_hook.receive(session, await request.body(), dict(request.headers), utc_now_naive())
    return JSONResponse(received.result, status_code=received.status)
