"""The routes Watchtower sends LinkedIn steps through (spec 36.5), under /api/v1 because those are the named contract. The work lives in gtm.modules.linkedin_send.

Each one takes Watchtower's own token, not a CRM session, and that token opens nothing else. A rep gets it from a signed-in CRM tab, through /linkedin/token.
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import JSONResponse

from app.core.dependencies import DBSession, DirectUser
from app.core.exceptions import UnauthorizedError
from gtm.modules.linkedin_send import diag, events, health, intake_log, loop, pairs, queue, tokens, verify, views, watching
from gtm.modules.linkedin_send.loop_schemas import ExpectationAck, ExpectationSeen, ExpectationState, OpenExpectations
from gtm.modules.linkedin_send.read_schemas import ConnectionsBody, ConnectionsResult, MonitorBody, MonitorResult, ObservedBody, ObservedResult, ProfilePairsBody, ProfilePairsResult, SweepBody, SweepResult
from gtm.modules.linkedin_send.schemas import DiagBody, DiagResult, SendAck, SendConfig, SendEvents, SendEventsResult, SendHealth, SendQueue, SendToken
from gtm.modules.linkedin_history import runs as history
from gtm.modules.linkedin_history.schemas import HistoryBatch, HistoryBatchResult, HistoryConfig, HistoryError
from gtm.modules.linkedin_history.vocabulary import MAX_BODY_BYTES
from gtm.modules.linkedin_watch import engage, posts, testmode
from gtm.modules.linkedin_watch.schemas import EngageAck, EngageAcked, EngageChecks, WatchedProfiles, WatchResults, WatchResultsTaken
from gtm.modules.watchtower.matching import when
from gtm.platform.identity import UserRecord
from gtm.platform import access_log
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["linkedin-send"])
_MOST = 50


async def _rep(session: DBSession, authorization: str | None = Header(default=None)) -> uuid.UUID:
    token = authorization.removeprefix("Bearer ").strip() if authorization and authorization.startswith("Bearer ") else None
    rep_id = tokens.read(token) if token else None
    person = await session.get(UserRecord, rep_id) if rep_id else None
    if person is None or not person.is_active or person.role == "agency":
        raise UnauthorizedError("This needs Watchtower's own token. Get one from a signed-in CRM tab.")
    return person.id


RepId = Annotated[uuid.UUID, Depends(_rep)]


@router.post("/linkedin/token", response_model=SendToken)
async def issue_linkedin_token(session: DBSession, user: DirectUser) -> SendToken:
    """From the rep's own signed-in session. A view-as session can't get one."""
    token, expires = tokens.issue(user.id, utc_now_naive())
    await access_log.record(session, actor_id=user.id, action="watchtower_send_connected", summary="Connected Watchtower for LinkedIn sending", target_type="user", target_id=user.id, detail={})
    await session.commit()
    return SendToken(token=token, expires_at=expires)


@router.get("/linkedin/config", response_model=SendConfig)
async def linkedin_config(session: DBSession, rep_id: RepId, tz: str | None = Query(default=None, max_length=64), x_beacon_client: str | None = Header(default=None), x_beacon_hours: str | None = Header(default=None), x_beacon_stats: str | None = Header(default=None)) -> SendConfig:
    """What this rep's Watchtower may do. It checks every 5 minutes, so the kill switch reaches it within that. X-Beacon-Hours: any means they chose any time."""
    return await views.config_for(session, rep_id, tz, x_beacon_client, utc_now_naive(), hours=x_beacon_hours, stats=x_beacon_stats)


@router.get("/linkedin/send-queue", response_model=SendQueue)
async def linkedin_send_queue(
    session: DBSession, rep_id: RepId, limit: int = Query(default=10, ge=1, le=_MOST), send_now_only: bool = Query(default=False, description="Only what a rep pressed Send now on, for outside working hours."), x_beacon_client: str | None = Header(default=None)
) -> SendQueue:
    """Approved items for the caller, Send now first, then oldest first, never more than today's remaining caps. A Watchtower older than the minimum gets none."""
    return SendQueue(items=await queue.next_items(session, rep_id, limit, utc_now_naive(), client=x_beacon_client, send_now_only=send_now_only))


@router.post("/linkedin/send-queue/ack", status_code=status.HTTP_204_NO_CONTENT)
async def linkedin_send_queue_ack(body: SendAck, session: DBSession, rep_id: RepId, x_beacon_client: str | None = Header(default=None)) -> None:
    sent_at = body.sent_at.replace(tzinfo=None) if body.sent_at else None
    await queue.acknowledge(session, rep_id, body.item_id, body.status, body.detail, sent_at, body.resolved_profile_url, utc_now_naive(), client=x_beacon_client)


@router.get("/linkedin/competitor-watch", response_model=WatchedProfiles)
async def linkedin_competitor_watch(session: DBSession, rep_id: RepId) -> WatchedProfiles:
    """The watch list as it is now, for the one Watchtower that reads it (spec 47.8). Everyone else's gets an empty list."""
    return await posts.watched_for(session, rep_id)


@router.post("/linkedin/competitor-watch/results", response_model=WatchResultsTaken)
async def linkedin_competitor_watch_results(body: WatchResults, session: DBSession, rep_id: RepId) -> WatchResultsTaken:
    """One profile's read: every post into the store once, deduped on its id, else its author and text."""
    if body.test:
        return await testmode.inject(session, rep_id, body, utc_now_naive())
    return await posts.take_results(session, rep_id, body, utc_now_naive())


@router.get("/linkedin/engage-checks", response_model=EngageChecks)
async def linkedin_engage_checks(session: DBSession, rep_id: RepId) -> EngageChecks:
    """This rep's open engage items, for Watchtower to look for in their own recent activity."""
    return await engage.checks_for(session, rep_id, utc_now_naive())


@router.post("/linkedin/engage-checks/ack", response_model=EngageAcked)
async def linkedin_engage_checks_ack(body: EngageAck, session: DBSession, rep_id: RepId) -> EngageAcked:
    """What Watchtower found for each item, found or not. A confirmed one closes for everyone it was for."""
    return EngageAcked(closed=await engage.acknowledge(session, rep_id, body, utc_now_naive()))


@router.get("/linkedin/verify-checks", response_model=verify.VerifyChecks)
async def linkedin_verify_checks(session: DBSession, rep_id: RepId, x_beacon_client: str | None = Header(default=None)) -> verify.VerifyChecks:
    """This rep's Mark sent steps for Watchtower to look for on LinkedIn, 10 at most. A verify item never sends anything."""
    return await verify.checks_for(session, rep_id, x_beacon_client)


@router.post("/linkedin/verify-checks/ack", response_model=verify.VerifyAcked)
async def linkedin_verify_checks_ack(body: verify.VerifyAck, session: DBSession, rep_id: RepId) -> verify.VerifyAcked:
    """What Watchtower found for each: confirmed, not_found or cant_check, and when it saw it."""
    return verify.VerifyAcked(taken=await verify.acknowledge(session, rep_id, body, utc_now_naive()))


@router.post("/linkedin/events", response_model=SendEventsResult)
async def linkedin_events(body: SendEvents, session: DBSession, rep_id: RepId) -> SendEventsResult:
    return SendEventsResult(**await events.take_in(session, rep_id, body.events, utc_now_naive()))


@router.post("/linkedin/health", status_code=status.HTTP_204_NO_CONTENT)
async def linkedin_health(body: SendHealth, session: DBSession, rep_id: RepId) -> None:
    """LinkedIn showed a warning (CAPTCHA, restricted, limit page): kept for admins to see. It stops nothing and tells nobody."""
    now = utc_now_naive()
    await health.report(session, rep_id, body.type, body.detail, when(body.at, now), now, version=body.version)
    await intake_log.record(session, rep_id, body.version, "health", [intake_log.Row({"type": body.type, "detail": diag.short(body.detail)}, intake_log.IGNORED, "recorded", None, "warning")])
    await session.commit()


@router.post("/linkedin/observed", response_model=ObservedResult)
async def linkedin_observed(body: ObservedBody, session: DBSession, rep_id: RepId) -> ObservedResult:
    """The Pending flip Watchtower saw on the rep's own profile tab: a confirmed Mark sent for their open connect step with that person."""
    return await watching.observed(session, rep_id, body, utc_now_naive())


@router.post("/linkedin/profile-pairs", response_model=ProfilePairsResult)
async def linkedin_profile_pairs(body: ProfilePairsBody, session: DBSession, rep_id: RepId) -> ProfilePairsResult:
    """A profile the rep opened: its public address with its member id. Learned for this rep only when the address is exactly one of their own prospects, so a Messaging row with that member id matches by address."""
    return await pairs.take_in(session, rep_id, body, utc_now_naive())


@router.post("/linkedin/sweep-sent", response_model=SweepResult)
async def linkedin_sweep_sent(body: SweepBody, session: DBSession, rep_id: RepId) -> SweepResult:
    """The rep's Sent invitations page: presence means pending, so those steps are confirmed. Absence proves nothing."""
    return await watching.sweep(session, rep_id, body, utc_now_naive())


@router.post("/linkedin/sweep-connections", response_model=ConnectionsResult)
async def linkedin_sweep_connections(body: ConnectionsBody, session: DBSession, rep_id: RepId) -> ConnectionsResult:
    """The rep's Connections page: each prospect on it is marked connected and the open connect step with them is confirmed (a connection is proof the request was sent)."""
    return await watching.connections(session, rep_id, body, utc_now_naive())


@router.post("/linkedin/monitor", response_model=MonitorResult)
async def linkedin_monitor(body: MonitorBody, session: DBSession, rep_id: RepId) -> MonitorResult:
    """The rep's own 1:1 conversations. Matched on person_url to a prospect only; everyone else is dropped unstored, and no message text is ever kept."""
    return await watching.monitor(session, rep_id, body, utc_now_naive())


@router.post("/linkedin/diag", response_model=DiagResult)
async def linkedin_diag(body: DiagBody, session: DBSession, rep_id: RepId, x_beacon_stats: str | None = Header(default=None)) -> DiagResult:
    """What Watchtower saw: the page type and a result word per event, never message or post content. Kept 30 days, 200 an hour per rep."""
    return await diag.take_in(session, rep_id, body, when, utc_now_naive(), stats=x_beacon_stats)


# LinkedIn history import (spec 48.3, the contract Claude confirmed for Watchtower 0.3.7). Refusals carry a code Watchtower acts on.
def _refused(refused: history.Refused) -> JSONResponse:
    return JSONResponse(status_code=refused.status, content={"code": refused.code, "detail": refused.detail})


@router.get("/linkedin/history-config", response_model=HistoryConfig)
async def linkedin_history_config(session: DBSession, rep_id: RepId) -> HistoryConfig:
    """Whether to import, and the open request's run. With no run, Watchtower never starts."""
    return await history.config_for(session, rep_id)


@router.post("/linkedin/history/request", response_model=HistoryConfig, responses={403: {"model": HistoryError}})
async def linkedin_history_request(session: DBSession, rep_id: RepId):
    """The popup's Import history now: the rep's own request, or the one already open."""
    try:
        await history.request(session, rep_id, rep_id, utc_now_naive())
    except history.Refused as refused:
        return _refused(refused)
    return await history.config_for(session, rep_id)


@router.post(
    "/linkedin/history", response_model=HistoryBatchResult,
    responses={code: {"model": HistoryError} for code in (403, 409, 413, 426)},
)  # fmt: skip
async def linkedin_history_batch(body: HistoryBatch, request: Request, session: DBSession, rep_id: RepId, x_beacon_client: str | None = Header(default=None)):
    """One batch of up to 10 conversations. Only people already in the CRM are kept; the rest are counted and dropped."""
    if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
        return _refused(history.Refused(413, "too_large", "A batch can be at most 2 MB."))
    try:
        return await history.take_in(session, rep_id, body, x_beacon_client, utc_now_naive())
    except history.Refused as refused:
        return _refused(refused)


# The closed loop with the CRM page (12 Nov 2026). Refusals carry a plain code Watchtower acts on.
@router.get("/linkedin/expectations/open", response_model=OpenExpectations)
async def linkedin_expectations_open(session: DBSession, rep_id: RepId) -> OpenExpectations:
    """This rep's live expectations, so a restarted Watchtower can rebuild its queue."""
    return await loop.open_for(session, rep_id, utc_now_naive())


@router.post("/linkedin/expectations/{expectation_id}/observed", response_model=ExpectationAck, responses={code: {"model": HistoryError} for code in (404, 409, 410)})
async def linkedin_expectation_observed(expectation_id: uuid.UUID, body: ExpectationSeen, session: DBSession, rep_id: RepId):
    """Watchtower saw this expected step happen: that step is confirmed, dated when it was seen. Idempotent: a second call answers already."""
    try:
        return await loop.observed(session, rep_id, expectation_id, body, utc_now_naive())
    except loop.Refused as refused:
        return JSONResponse(status_code=refused.status, content={"code": refused.code, "detail": refused.detail})


@router.post("/linkedin/expectations/{expectation_id}/closed", response_model=ExpectationState, responses={404: {"model": HistoryError}})
async def linkedin_expectation_closed(expectation_id: uuid.UUID, session: DBSession, rep_id: RepId):
    """Watchtower dropped the item from its queue."""
    try:
        return await loop.closed(session, rep_id, expectation_id, utc_now_naive())
    except NotFound:
        return JSONResponse(status_code=404, content={"code": "unknown_expectation", "detail": "That isn't one of this rep's expectations."})
