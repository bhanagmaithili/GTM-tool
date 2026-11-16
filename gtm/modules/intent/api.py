"""Intent tracking: the owner's alerts, the "Check intent now" button and its settings."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, File, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.intake import keys
from gtm.modules.intent import alerts, marketing, recotap_upload, reply_tasks, reply_upload, schedule, watchlist
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.schemas import AlertView, CheckNow, CheckStarted, IntentOverview, IntentSettings, IntentSettingsChange, ResolveAlert, SnoozeAlert
from gtm.modules.intent.vocabulary import JUNK_TAG, TRIGGER_FRESH_DAYS, is_watching
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.config import get_settings
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/intent", tags=["intent"])


@router.get("/alerts/mine", response_model=list[AlertView])
async def get_my_intent_alerts(session: DbSession, actor: CurrentActor) -> list[AlertView]:
    """High-intent alerts on the deals you own: the High intent list at home."""
    return await alerts.mine(session, actor.user_id, utc_now_naive().date())


@router.get("/deals/{deal_id}/alert", response_model=AlertView)
async def get_deal_intent_alert(deal_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> AlertView:
    """What's behind a deal's blinker."""
    return await alerts.for_deal(session, deal_id, utc_now_naive().date())


@router.post("/alerts/{alert_id}/resolve", status_code=status.HTTP_204_NO_CONTENT)
async def resolve_intent_alert(alert_id: uuid.UUID, body: ResolveAlert, session: DbSession, actor: CurrentActor) -> None:
    await alerts.resolve(session, alert_id, actor.user_id, body.note, utc_now_naive())


@router.post("/alerts/{alert_id}/snooze", status_code=status.HTTP_204_NO_CONTENT)
async def snooze_intent_alert(alert_id: uuid.UUID, body: SnoozeAlert, session: DbSession, _actor: CurrentActor) -> None:
    await alerts.snooze(session, alert_id, body.until, utc_now_naive().date())


@router.post("/check", response_model=CheckStarted, status_code=status.HTTP_202_ACCEPTED)
async def check_intent_now(body: CheckNow, session: DbSession, actor: CurrentActor) -> CheckStarted:
    """Check one deal's or account's intent now. It starts within a minute, whatever the schedule says."""
    deal = await session.get(DealRecord, body.deal_id) if body.deal_id else None
    if body.deal_id and (deal is None or deal.deleted_at is not None):
        raise NotFound("That deal doesn't exist.")
    account_id = deal.company_id if deal else body.account_id
    account = await session.get(AccountRecord, account_id) if account_id else None
    if account is None:
        raise Unprocessable("Pick a deal or account that has a company to check.")
    any_flagged = await session.scalar(select(func.count()).select_from(DealRecord).where(DealRecord.company_id == account.id, DealRecord.deleted_at.is_(None), DealRecord.do_not_target.is_(True)))
    if any_flagged or account.disposition == "do_not_target":
        raise Conflict("This account is marked do not target, so it isn't checked.")
    if deal is not None and JUNK_TAG in (deal.tags or []):
        raise Conflict("This deal is tagged as a junk marketing lead, so it isn't checked. Remove the tag to track it.")
    if deal is not None and not is_watching(deal.keep_watching, deal.watch_until, utc_now_naive().date()):
        raise Conflict("Someone asked not to watch this deal. Turn it back on in its History tab to check it.")
    run = await schedule.check_now(session, actor.user_id, domain_value=account.domain, company_id=account.id, company_name=account.name, deal_id=deal.id if deal else None, sourcing_account_id=None, now=utc_now_naive())
    return CheckStarted(run_id=run.id, domain=account.domain or "")


def _require_set_up(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up sourcing isn't part of your role.")


async def _overview(session: DbSession, actor: Actor) -> IntentOverview:
    settings = schedule.settings_of(await load_settings(session))
    segments = dict((await session.execute(select(IntentWatchRecord.segment, func.count()).group_by(IntentWatchRecord.segment))).tuples().all())
    w = IntentWatchRecord
    now = utc_now_naive()
    fresh = (w.trigger_reason.is_not(None), or_(w.triggered_at.is_(None), w.triggered_at >= now - timedelta(days=TRIGGER_FRESH_DAYS)))
    by_reason = dict((await session.execute(select(w.trigger_reason, func.count()).where(*fresh).group_by(w.trigger_reason))).tuples().all())
    stale = await session.scalar(select(func.count()).select_from(w).where(w.trigger_reason.is_not(None), w.triggered_at < now - timedelta(days=TRIGGER_FRESH_DAYS))) or 0
    failing = await session.scalar(select(func.count()).select_from(w).where(w.failed_checks > 0, or_(w.last_checked_at.is_(None), w.last_failed_at > w.last_checked_at))) or 0
    app_settings = get_settings()
    return IntentOverview(
        can_edit=actor.can("manage_sourcing"), schedule_allowed=app_settings.is_production or app_settings.sourcing_enable_nonprod_schedule, settings=IntentSettings(**settings), segments=segments, triggered=sum(by_reason.values()), triggered_by=by_reason, stale_flags=stale, check_failing=failing,
        last_planned_on=settings.get("last_planned_on"),
    )  # fmt: skip


@router.get("/settings", response_model=IntentOverview)
async def get_intent_settings(session: DbSession, actor: CurrentActor) -> IntentOverview:
    _require_set_up(actor)
    return await _overview(session, actor)


@router.put("/settings", response_model=IntentOverview)
async def save_intent_settings(body: IntentSettingsChange, session: DbSession, actor: CurrentActor) -> IntentOverview:
    _require_set_up(actor)
    await schedule.save_settings(session, actor.user_id, body.model_dump(exclude_unset=True, exclude_none=True), utc_now_naive())
    return await _overview(session, actor)


@router.post("/marketing-signals", response_model=marketing.MarketingResult, status_code=status.HTTP_202_ACCEPTED)
async def receive_marketing_signals(body: marketing.MarketingBatch, session: DbSession, _key: keys.Sender) -> marketing.MarketingResult:
    """For marketing tools, with an integration key in X-Beacon-Key: up to 100 engagement events, each kept once by its event_id.

    Switched off by default (Intent settings): while off, nothing is stored and the answer says disabled. Creates no alert and tells no rep.
    """
    result = await marketing.ingest(session, body.events, utc_now_naive())
    await session.commit()
    return result


def _require_marketing(actor: Actor) -> None:
    if not (actor.can("marketing_workspace") or actor.can("manage_sourcing")):
        raise Forbidden("Marketing signals are for the Marketing team.")


@router.post("/marketing-signals/upload", response_model=reply_upload.ReplyUploadResult)
async def upload_newsletter_replies(session: DbSession, actor: CurrentActor, file: UploadFile = File(...), dry_run: bool = False) -> reply_upload.ReplyUploadResult:
    """A CSV of newsletter replies (columns: email, reply, date, optional name and newsletter). Each row becomes one signal on that person's account, once.

    Dry run first: it reports what would be kept and writes nothing. While the marketing-signals switch is off nothing is kept.
    """
    _require_marketing(actor)
    content = await file.read(reply_upload.MAX_BYTES + 1)
    if len(content) > reply_upload.MAX_BYTES:
        raise Unprocessable("That file is too large (2 MB at most).")
    try:
        result = await reply_upload.upload(session, content, utc_now_naive(), uploader_id=actor.user_id, dry_run=dry_run)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    if dry_run:
        await session.rollback()
    else:
        await session.commit()
    return result


@router.post("/marketing-signals/recotap-upload", response_model=recotap_upload.RecotapUploadResult)
async def upload_recotap_accounts(
    session: DbSession, actor: CurrentActor, file: UploadFile = File(...), dry_run: bool = False, kind: Literal["ad_engagement", "high_intent_page_visit"] = "ad_engagement",
) -> recotap_upload.RecotapUploadResult:
    """A Recotap export of engaged (ad) or visiting (website) accounts: a domain column and, optionally, name, type, date, campaign, page, score, journey stage.

    Each row becomes one signal on that account, once. `kind` is what a row means when it has no type column. Dry run first: it reports what would be kept and writes nothing.
    While the marketing-signals switch is off nothing is kept.
    """
    _require_marketing(actor)
    content = await file.read(recotap_upload.MAX_BYTES + 1)
    if len(content) > recotap_upload.MAX_BYTES:
        raise Unprocessable("That file is too large (2 MB at most).")
    try:
        result = await recotap_upload.upload(session, content, utc_now_naive(), default_kind=kind, dry_run=dry_run)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    if dry_run:
        await session.rollback()
    else:
        await session.commit()
    return result


class MarketingSignalsStatus(BaseModel):
    enabled: bool = Field(description="Whether the marketing-signals switch (Intent settings) is on. While off, uploads and incoming events keep nothing.")


@router.get("/marketing-signals/status", response_model=MarketingSignalsStatus)
async def marketing_signals_status(session: DbSession, actor: CurrentActor) -> MarketingSignalsStatus:
    """Whether marketing signals are on, for the labels on the upload cards."""
    _require_marketing(actor)
    return MarketingSignalsStatus(enabled=await marketing.enabled(session))


@router.get("/marketing-signals/stats", response_model=reply_tasks.SignalStats)
async def marketing_signal_stats(session: DbSession, actor: CurrentActor, days: int = Query(30, ge=1, le=365)) -> reply_tasks.SignalStats:
    """How many marketing signals were acted on, how many within 2 days, and how many accounts then had a meeting within 30 days."""
    _require_marketing(actor)
    return await reply_tasks.stats(session, utc_now_naive() - timedelta(days=days), days)


@router.post("/marketing-signals/{signal_id}/acted")
async def mark_marketing_signal_acted(signal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> dict[str, Any]:
    """Someone followed up on this signal. Stamps the time and who, once, and closes its task on My day."""
    _require_marketing(actor)
    signal = await session.get(IntentSignalRecord, signal_id)
    if signal is None or signal.source != "marketing":
        raise NotFound("No such marketing signal.")
    changed = await reply_tasks.mark_acted(session, signal, actor.user_id, utc_now_naive())
    await session.commit()
    return {"id": signal.id, "acted_on_at": signal.acted_on_at, "changed": changed}


@router.get("/marketing-signals")
async def list_marketing_signals(
    session: DbSession,
    actor: CurrentActor,
    domain: str | None = None,
    workspace: Literal["sales", "partner"] | None = None,
    since: date | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[dict[str, Any]]:
    """What marketing pushed in, newest first: for the Partner agent's feed and the Replies page. Marketing and sourcing setup roles."""
    _require_marketing(actor)
    s = IntentSignalRecord
    query = select(s).where(s.source == "marketing").order_by(s.created_at.desc()).limit(limit)
    if domain:
        query = query.where(s.domain == domain.strip().lower())
    if workspace:
        query = query.where(s.extra["marketing"]["workspace"].astext == workspace)
    if since:
        query = query.where(s.created_at >= datetime(since.year, since.month, since.day))
    return [marketing.view(row) for row in (await session.scalars(query)).all()]


@router.get("/partner-preview")
async def partner_intent_preview(session: DbSession, actor: CurrentActor) -> list[dict[str, str | None]]:
    """Dry run for switching partner intent on: which Partnerships accounts would be checked, in which segment, and which rows move out of Sales. Writes nothing."""
    _require_set_up(actor)
    return await watchlist.partner_preview(session, utc_now_naive())
