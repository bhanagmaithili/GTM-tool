"""
Settings endpoints — workspace-level configuration.
"""
from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlmodel import select as sm_select

from app.config import settings
from app.clients.gmail_sender import GMAIL_RECONNECT_REQUIRED_ERROR
from app.core.dependencies import AdminUser, CurrentUser, DBSession, DirectAdminUser
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.analytics_defaults import build_default_analytics_settings
from app.models.settings import (
    DealVisibilityRead,
    DealVisibilityUpdate,
    DealStageSettingsRead,
    DealStageSettingsUpdate,
    DealFunnelSettingsRead,
    DealFunnelSettingsUpdate,
    GmailConnectUrlRead,
    PipelineSummarySettingsRead,
    PipelineSummarySettingsUpdate,
    PreMeetingAutomationSettingsRead,
    ReportSenderSettingsRead,
    ReportSenderSettingsUpdate,
    SalesReportSettingsRead,
    SalesReportSettingsUpdate,
    SalesAnalyticsRosterRead,
    SalesAnalyticsRosterUpdate,
    ProspectStageSettingsRead,
    ProspectStageSettingsUpdate,
    PreMeetingAutomationSettingsUpdate,
    StageBucketSettings,
    ProspectVisibilityRead,
    ProspectVisibilityUpdate,
    SyncScheduleSettingsRead,
    SyncScheduleSettingsUpdate,
    TeamActivityReportSettingsRead,
    TeamActivityReportSettingsUpdate,
    WeeklyDigestSettingsRead,
    WeeklyDigestSettingsUpdate,
    WorkspaceSettings,
    ZippySystemPromptRead,
    ZippySystemPromptUpdate,
)
from app.models.user import User
from app.models.user_email_connection import UserEmailConnection
from app.services.email_connections import connection_for_mailbox_stmt, primary_connection_stmt
from app.services.deal_stages import (
    DEFAULT_DEAL_STAGE_SETTINGS,
    filter_funnel_config_to_stage_ids,
    get_configured_deal_stage_ids,
    normalize_deal_stage_settings,
)
from app.services.gmail_oauth import (
    CALENDAR_SCOPE,
    CONNECT_COOKIE,
    GMAIL_SEND_SCOPE,
    GOOGLE_EMAIL_SCOPE,
    build_gmail_connect_url,
    consume_connect_state,
    exchange_gmail_code,
    new_connect_state,
    set_connect_cookie,
)
from app.services.meeting_automation import normalize_pre_meeting_settings, run_due_pre_meeting_intel_once
from app.services.permissions import require_workspace_permission
from app.services.sync_settings import (
    merge_sync_settings_block,
    merge_sync_settings_keys,
    report_config_fields,
    report_schedule_reset,
)
from app.services.us_pod_call_report import INDIA_DEFAULT_SALES_REPORT_SETTINGS, normalize_sales_report_settings
from app.services.weekly_digest import WEEKLY_DIGEST_CONFIG_KEY, normalize_weekly_digest_settings
from app.services.team_activity_report import (
    TEAM_ACTIVITY_REPORT_CONFIG_KEY,
    load_team_activity_report_settings,
    normalize_team_activity_report_settings,
)

router = APIRouter(prefix="/settings", tags=["settings"])

_DEFAULT_DEAL_FUNNEL = {
    "active": [
        "reprospect",
        "discovery_scheduled",
        "discovery_done",
        "demo_scheduled",
        "demo_done",
        "qualified_lead",
        "poc_agreed",
        "poc_wip",
        "poc_done",
        "commercial_negotiation",
        "msa_review",
    ],
    "inactive": ["closed_won", "churned", "not_a_fit", "cold", "closed_lost", "on_hold", "nurture", "closed"],
    "tofu": ["discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed"],
    "mofu": ["poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop"],
    "bofu": ["closed_won"],
    "visible_cards": ["active", "inactive", "tofu", "mofu", "bofu", "total"],
}
_DEFAULT_PROSPECT_FUNNEL = {
    "active": ["outreach", "in_progress", "meeting_booked"],
    "inactive": ["negative_response", "no_response", "not_a_fit"],
    "tofu": ["outreach"],
    "mofu": ["in_progress"],
    "bofu": ["meeting_booked"],
    "visible_cards": ["active", "inactive", "tofu", "mofu", "bofu", "total"],
}
_SUMMARY_CARD_KEYS = {"active", "inactive", "tofu", "mofu", "bofu", "total"}
_PROSPECT_STAGES = {"outreach", "in_progress", "meeting_booked", "negative_response", "no_response", "not_a_fit"}
_DEFAULT_SALES_ANALYTICS_EMAILS = ["jacob@beacon.li"]


async def _get_or_create(session) -> WorkspaceSettings:
    """Return the single settings row, creating it with defaults if absent."""
    row = await session.get(WorkspaceSettings, 1)
    if row is None:
        row = WorkspaceSettings(
            id=1,
            deal_funnel_config=_DEFAULT_DEAL_FUNNEL,
            deal_stage_settings=[dict(item) for item in DEFAULT_DEAL_STAGE_SETTINGS],
            prospect_funnel_config=_DEFAULT_PROSPECT_FUNNEL,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
    elif not row.deal_stage_settings:
        row.deal_stage_settings = [dict(item) for item in DEFAULT_DEAL_STAGE_SETTINGS]
        session.add(row)
        await session.commit()
        await session.refresh(row)
    changed = False
    if not row.pre_meeting_automation_settings:
        row.pre_meeting_automation_settings = normalize_pre_meeting_settings(None)
        changed = True
    if changed:
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


def _normalized_pre_meeting_settings(value: dict | None) -> PreMeetingAutomationSettingsRead:
    return PreMeetingAutomationSettingsRead(**normalize_pre_meeting_settings(value))


def _sales_analytics_default_emails(config: dict | None) -> list[str]:
    raw = (config or {}).get("sales_analytics_default_emails")
    emails = raw if isinstance(raw, list) else _DEFAULT_SALES_ANALYTICS_EMAILS
    cleaned = []
    seen = set()
    for item in emails:
        email = str(item or "").strip().lower()
        if email and email not in seen:
            cleaned.append(email)
            seen.add(email)
    return cleaned or list(_DEFAULT_SALES_ANALYTICS_EMAILS)


async def _normalized_sales_analytics_roster(session, row: WorkspaceSettings) -> SalesAnalyticsRosterRead:
    config = {
        **build_default_analytics_settings(),
        **(row.analytics_settings or {}),
    }
    active_users = (
        await session.execute(sm_select(User.id, User.email).where(User.is_active == True))  # noqa: E712
    ).all()
    active_ids = {str(user.id) for user in active_users}
    active_id_by_email = {str(user.email or "").strip().lower(): str(user.id) for user in active_users if user.email}
    default_emails = _sales_analytics_default_emails(config)

    user_ids = []
    seen = set()
    for value in config.get("sales_analytics_user_ids") or []:
        user_id = str(value or "").strip()
        if user_id in active_ids and user_id not in seen:
            user_ids.append(user_id)
            seen.add(user_id)
    if not config.get("sales_analytics_roster_configured"):
        for email in default_emails:
            user_id = active_id_by_email.get(email)
            if user_id and user_id not in seen:
                user_ids.append(user_id)
                seen.add(user_id)
    return SalesAnalyticsRosterRead(user_ids=user_ids, default_emails=default_emails)


def _normalized_bucket_config(value: dict | None, default: dict[str, list[str]]) -> StageBucketSettings:
    raw = value if isinstance(value, dict) else {}
    return StageBucketSettings(
        active=list(raw.get("active") or default.get("active") or []),
        inactive=list(raw.get("inactive") or default.get("inactive") or []),
        tofu=list(raw.get("tofu") or default["tofu"]),
        mofu=list(raw.get("mofu") or default["mofu"]),
        bofu=list(raw.get("bofu") or default["bofu"]),
    )


def _normalized_deal_funnel_config(value: dict | None) -> DealFunnelSettingsRead:
    normalized = _normalized_bucket_config(value, _DEFAULT_DEAL_FUNNEL)
    return DealFunnelSettingsRead(tofu=normalized.tofu, mofu=normalized.mofu, bofu=normalized.bofu)


def _normalized_visible_cards(value: dict | None, defaults: dict) -> list[str]:
    visible_cards = value.get("visible_cards") if isinstance(value, dict) else None
    if not isinstance(visible_cards, list):
        visible_cards = defaults.get("visible_cards")
    normalized = [card for card in visible_cards or [] if card in _SUMMARY_CARD_KEYS]
    return normalized or list(defaults.get("visible_cards") or ["active", "inactive", "tofu", "mofu", "bofu", "total"])


def _normalized_pipeline_summary_settings(row: WorkspaceSettings) -> PipelineSummarySettingsRead:
    allowed_deal_stage_ids = [stage["id"] for stage in normalize_deal_stage_settings(row.deal_stage_settings)]
    normalized_deal_funnel = filter_funnel_config_to_stage_ids(row.deal_funnel_config, allowed_deal_stage_ids, _DEFAULT_DEAL_FUNNEL)
    return PipelineSummarySettingsRead(
        deal={
            **_normalized_bucket_config(normalized_deal_funnel, _DEFAULT_DEAL_FUNNEL).model_dump(),
            "visible_cards": _normalized_visible_cards(normalized_deal_funnel, _DEFAULT_DEAL_FUNNEL),
        },
        prospect={
            **_normalized_bucket_config(row.prospect_funnel_config, _DEFAULT_PROSPECT_FUNNEL).model_dump(),
            "visible_cards": _normalized_visible_cards(row.prospect_funnel_config, _DEFAULT_PROSPECT_FUNNEL),
        },
    )


def _validate_funnel_stage_ids(stage_ids: list[str], allowed_stages: set[str] | list[str], scope: str) -> None:
    allowed = set(allowed_stages)
    invalid = [stage for stage in stage_ids if stage not in allowed]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown {scope} stages in funnel settings: {', '.join(sorted(set(invalid)))}")


def _validate_visible_cards(cards: list[str], scope: str) -> None:
    invalid = [card for card in cards if card not in _SUMMARY_CARD_KEYS]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown {scope} summary cards: {', '.join(sorted(set(invalid)))}")


@router.get("/workspace", response_model=dict)
async def get_workspace_settings(session: DBSession, _user: CurrentUser):
    """Return a compact snapshot of workspace-level settings."""
    row = await _get_or_create(session)
    normalized_deal_stages = normalize_deal_stage_settings(row.deal_stage_settings)
    return {
        "id": row.id,
        "deal_stage_settings": normalized_deal_stages,
        "pipeline_summary": _normalized_pipeline_summary_settings(row).model_dump(),
        "pre_meeting_automation_settings": _normalized_pre_meeting_settings(
            row.pre_meeting_automation_settings
        ).model_dump(),
        "sync_schedule_settings": _normalized_sync_schedule(row.sync_schedule_settings).model_dump(),
        "updated_at": datetime.utcnow().isoformat(),
    }


@router.get("/deal-stages", response_model=DealStageSettingsRead)
async def get_deal_stage_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return DealStageSettingsRead(stages=normalize_deal_stage_settings(row.deal_stage_settings))


@router.patch("/deal-stages", response_model=DealStageSettingsRead)
async def update_deal_stage_settings(body: DealStageSettingsUpdate, session: DBSession, _admin: AdminUser):
    stages = normalize_deal_stage_settings([stage.model_dump() for stage in body.stages])
    if not stages:
        raise HTTPException(status_code=422, detail="At least one deal stage is required")

    stage_ids = [stage["id"] for stage in stages]
    row = await _get_or_create(session)

    # Removing a stage that still HOLDS deals would orphan them: deals.stage is
    # an unconstrained varchar, so the rows silently keep the deleted id, render
    # as a ghost board column, and drop out of stage-driven analytics. Refuse
    # with the counts so the admin migrates the deals first (this is exactly how
    # the "new_stage_18 looks invalid" incident happened).
    previous_ids = {
        stage["id"] for stage in normalize_deal_stage_settings(row.deal_stage_settings)
    }
    removed_ids = previous_ids - set(stage_ids)
    if removed_ids:
        from app.models.deal import Deal

        from sqlalchemy import func, select

        occupied = (
            await session.execute(
                select(Deal.stage, func.count(Deal.id))
                .where(Deal.stage.in_(removed_ids))
                .group_by(Deal.stage)
            )
        ).all()
        if occupied:
            detail = ", ".join(f"'{stage}' has {count} deal(s)" for stage, count in occupied)
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Cannot remove stages that still contain deals: {detail}. "
                    "Move those deals to another stage first."
                ),
            )
    row.deal_stage_settings = stages
    row.deal_funnel_config = filter_funnel_config_to_stage_ids(row.deal_funnel_config, stage_ids, _DEFAULT_DEAL_FUNNEL)
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return DealStageSettingsRead(stages=normalize_deal_stage_settings(row.deal_stage_settings))


_DEFAULT_PROSPECT_STAGES = [
    {"id": "outreach", "label": "Outreach", "group": "active", "color": "#2563eb"},
    {"id": "in_progress", "label": "In Progress", "group": "active", "color": "#7c3aed"},
    {"id": "meeting_booked", "label": "Meeting Booked", "group": "active", "color": "#0ea5e9"},
    {"id": "negative_response", "label": "Negative Response", "group": "closed", "color": "#ef4444"},
    {"id": "no_response", "label": "No Response", "group": "closed", "color": "#94a3b8"},
    {"id": "not_a_fit", "label": "Not a Fit", "group": "closed", "color": "#9ca3af"},
]


def _normalize_prospect_stage_settings(raw: list[dict] | None) -> list[dict]:
    if not raw:
        return _DEFAULT_PROSPECT_STAGES
    stages = []
    for stage in raw:
        if not isinstance(stage, dict) or not stage.get("id"):
            continue
        stages.append({
            "id": stage["id"],
            "label": stage.get("label") or stage["id"].replace("_", " ").title(),
            "group": stage.get("group", "active") if stage.get("group") in ("active", "closed") else "active",
            "color": stage.get("color") or "#94a3b8",
        })
    return stages or _DEFAULT_PROSPECT_STAGES


@router.get("/prospect-stages", response_model=ProspectStageSettingsRead)
async def get_prospect_stage_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return ProspectStageSettingsRead(stages=_normalize_prospect_stage_settings(row.prospect_stage_settings))


@router.patch("/prospect-stages", response_model=ProspectStageSettingsRead)
async def update_prospect_stage_settings(body: ProspectStageSettingsUpdate, session: DBSession, _admin: AdminUser):
    stages = _normalize_prospect_stage_settings([stage.model_dump() for stage in body.stages])
    if not stages:
        raise HTTPException(status_code=422, detail="At least one prospect stage is required")

    stage_ids = [stage["id"] for stage in stages]
    row = await _get_or_create(session)
    row.prospect_stage_settings = stages
    row.prospect_funnel_config = filter_funnel_config_to_stage_ids(row.prospect_funnel_config, stage_ids, _DEFAULT_PROSPECT_FUNNEL)
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return ProspectStageSettingsRead(stages=_normalize_prospect_stage_settings(row.prospect_stage_settings))


def _has_scope(token_data: dict | None, scope: str) -> bool:
    if not isinstance(token_data, dict):
        return False
    return scope in set(token_data.get("scopes") or [])


async def _report_sender_status(session: DBSession) -> ReportSenderSettingsRead:
    row = await _get_or_create(session)
    return ReportSenderSettingsRead(
        configured=bool(
            row.report_sender_email
            and row.report_sender_connected_email
            and row.report_sender_token_data
            and _has_scope(row.report_sender_token_data, GMAIL_SEND_SCOPE)
            and row.report_sender_last_error != GMAIL_RECONNECT_REQUIRED_ERROR
        ),
        sender_email=row.report_sender_email,
        connected_email=row.report_sender_connected_email,
        connected_at=row.report_sender_connected_at,
        last_error=row.report_sender_last_error,
        has_send_scope=_has_scope(row.report_sender_token_data, GMAIL_SEND_SCOPE),
    )


@router.get("/deal-funnel", response_model=DealFunnelSettingsRead)
async def get_deal_funnel_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _normalized_deal_funnel_config(row.deal_funnel_config)


@router.patch("/deal-funnel", response_model=DealFunnelSettingsRead)
async def update_deal_funnel_settings(body: DealFunnelSettingsUpdate, session: DBSession, _admin: AdminUser):
    allowed_deal_stage_ids = await get_configured_deal_stage_ids(session)
    _validate_funnel_stage_ids(body.tofu, allowed_deal_stage_ids, "deal")
    _validate_funnel_stage_ids(body.mofu, allowed_deal_stage_ids, "deal")
    _validate_funnel_stage_ids(body.bofu, allowed_deal_stage_ids, "deal")

    row = await _get_or_create(session)
    row.deal_funnel_config = {
        "tofu": body.tofu,
        "mofu": body.mofu,
        "bofu": body.bofu,
    }
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _normalized_deal_funnel_config(row.deal_funnel_config)


@router.get("/pipeline-summary", response_model=PipelineSummarySettingsRead)
async def get_pipeline_summary_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _normalized_pipeline_summary_settings(row)


@router.patch("/pipeline-summary", response_model=PipelineSummarySettingsRead)
async def update_pipeline_summary_settings(
    body: PipelineSummarySettingsUpdate,
    session: DBSession,
    _admin: AdminUser,
):
    allowed_deal_stage_ids = await get_configured_deal_stage_ids(session)
    for bucket in (body.deal.active, body.deal.inactive, body.deal.tofu, body.deal.mofu, body.deal.bofu):
        _validate_funnel_stage_ids(bucket, allowed_deal_stage_ids, "deal")
    for bucket in (body.prospect.active, body.prospect.inactive, body.prospect.tofu, body.prospect.mofu, body.prospect.bofu):
        _validate_funnel_stage_ids(bucket, _PROSPECT_STAGES, "prospect")
    _validate_visible_cards(body.deal.visible_cards, "deal")
    _validate_visible_cards(body.prospect.visible_cards, "prospect")

    row = await _get_or_create(session)
    row.deal_funnel_config = {
        "active": body.deal.active,
        "inactive": body.deal.inactive,
        "tofu": body.deal.tofu,
        "mofu": body.deal.mofu,
        "bofu": body.deal.bofu,
        "visible_cards": body.deal.visible_cards,
    }
    row.prospect_funnel_config = {
        "active": body.prospect.active,
        "inactive": body.prospect.inactive,
        "tofu": body.prospect.tofu,
        "mofu": body.prospect.mofu,
        "bofu": body.prospect.bofu,
        "visible_cards": body.prospect.visible_cards,
    }
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _normalized_pipeline_summary_settings(row)


@router.get("/pre-meeting-automation", response_model=PreMeetingAutomationSettingsRead)
async def get_pre_meeting_automation_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _normalized_pre_meeting_settings(row.pre_meeting_automation_settings)


@router.patch("/pre-meeting-automation", response_model=PreMeetingAutomationSettingsRead)
async def update_pre_meeting_automation_settings(
    body: PreMeetingAutomationSettingsUpdate,
    session: DBSession,
    _admin: AdminUser,
):
    if body.send_hours_before < 1 or body.send_hours_before > 168:
        raise HTTPException(status_code=422, detail="send_hours_before must be between 1 and 168")
    if body.generate_hours_before < body.send_hours_before or body.generate_hours_before > 168:
        raise HTTPException(status_code=422, detail="generate_hours_before must be between send_hours_before and 168")

    row = await _get_or_create(session)
    # Normalize before persisting so send_mode / send_time / timezone are
    # validated (bad values fall back to safe defaults instead of being stored).
    row.pre_meeting_automation_settings = normalize_pre_meeting_settings(body.model_dump())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _normalized_pre_meeting_settings(row.pre_meeting_automation_settings)


@router.post("/pre-meeting-automation/run-now", response_model=dict)
async def run_pre_meeting_automation_now(session: DBSession, _admin: AdminUser):
    _ = session
    # Manual admin trigger — bypass the daily-time window so it sends now.
    return await run_due_pre_meeting_intel_once(force_time=True)


# ── Zippy system prompt ──────────────────────────────────────────────────────
#
# Readable by all authenticated users (so everyone can see what Zippy knows).
# Writable only by admins.

@router.get("/zippy-system-prompt", response_model=ZippySystemPromptRead)
async def get_zippy_system_prompt(session: DBSession, _user: CurrentUser):
    from app.services.zippy_agent import SYSTEM_PROMPT as DEFAULT_ZIPPY_PROMPT

    row = await _get_or_create(session)
    override = (row.zippy_system_prompt or "").strip()
    if override:
        return ZippySystemPromptRead(prompt=override, is_default=False)
    return ZippySystemPromptRead(prompt=DEFAULT_ZIPPY_PROMPT, is_default=True)


@router.patch("/zippy-system-prompt", response_model=ZippySystemPromptRead)
async def update_zippy_system_prompt(
    body: ZippySystemPromptUpdate,
    session: DBSession,
    _admin: AdminUser,
):
    from app.services.zippy_agent import SYSTEM_PROMPT as DEFAULT_ZIPPY_PROMPT

    row = await _get_or_create(session)
    cleaned = (body.prompt or "").strip()
    # Empty string resets to the built-in default so admins can back out of a
    # bad edit without needing a redeploy.
    row.zippy_system_prompt = cleaned or None
    session.add(row)
    await session.commit()
    await session.refresh(row)
    if row.zippy_system_prompt:
        return ZippySystemPromptRead(prompt=row.zippy_system_prompt, is_default=False)
    return ZippySystemPromptRead(prompt=DEFAULT_ZIPPY_PROMPT, is_default=True)


SYNC_DEFAULTS = {
    "tldv_sync_enabled": True,
    "tldv_sync_interval_minutes": 5,
    "tldv_page_size": 10,
    "tldv_max_pages": 2,
    "tldv_last_synced_at": None,
    "email_sync_interval_seconds": 180,
    "deal_health_hour": 2,
}


def _normalized_sync_schedule(value: dict | None) -> SyncScheduleSettingsRead:
    merged = {**SYNC_DEFAULTS, **(value or {})}
    # The tl;dv sync now keeps its cursor in its own block
    # (tldv_sync.last_synced_at) instead of the legacy top-level key; surface
    # the live value so the Settings "Last synced" label doesn't freeze.
    tldv_block = merged.get("tldv_sync")
    if isinstance(tldv_block, dict) and tldv_block.get("last_synced_at"):
        merged["tldv_last_synced_at"] = tldv_block["last_synced_at"]
    return SyncScheduleSettingsRead(**merged)


def _sales_report_settings_from_sync(
    value: dict | None,
    *,
    key: str = "sales_report",
    defaults: dict | None = None,
) -> SalesReportSettingsRead:
    raw = value.get(key) if isinstance(value, dict) else None
    return SalesReportSettingsRead(
        **normalize_sales_report_settings(raw if isinstance(raw, dict) else None, defaults=defaults)
    )


async def _update_sales_report_settings_block(
    body: SalesReportSettingsUpdate,
    session: DBSession,
    *,
    key: str,
    defaults: dict | None = None,
) -> SalesReportSettingsRead:
    row = await _get_or_create(session)
    raw = (row.sync_schedule_settings or {}).get(key)
    current = normalize_sales_report_settings(raw if isinstance(raw, dict) else None, defaults=defaults)
    updates = body.model_dump(exclude_unset=True)
    # Forget "today's report already went out" only when a schedule value
    # actually CHANGES. The Settings UI PATCHes the whole object on every save,
    # so testing mere presence cleared the dedup keys on unrelated edits (adding
    # a recipient, toggling skip_weekends) and the next 15-minute beat tick
    # re-delivered that morning's daily/weekly report to everyone.
    schedule_keys = {"send_timezone", "send_hour", "send_minute", "send_days", "weekly_report_day"}
    reset: dict = {}
    if any(key in updates and updates[key] != current.get(key) for key in schedule_keys):
        reset = report_schedule_reset(("daily", "weekly"))
    current.update(reset)
    current.update(updates)
    normalized = normalize_sales_report_settings(current, defaults=defaults)
    # Merge only this block's config (plus any reset) — never the whole blob,
    # and never send bookkeeping read before a report claimed its send.
    await merge_sync_settings_block(session, key, {**report_config_fields(normalized), **reset})
    await session.commit()
    return SalesReportSettingsRead(**normalized)


@router.get("/sync-schedule", response_model=SyncScheduleSettingsRead)
async def get_sync_schedule(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _normalized_sync_schedule(row.sync_schedule_settings)


@router.patch("/sync-schedule", response_model=SyncScheduleSettingsRead)
async def update_sync_schedule(body: SyncScheduleSettingsUpdate, session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    current = {**SYNC_DEFAULTS, **(row.sync_schedule_settings or {})}
    updates = body.model_dump(exclude_unset=True)
    current.update(updates)
    # Clamp values
    current["tldv_sync_interval_minutes"] = max(1, min(60, current["tldv_sync_interval_minutes"]))
    current["tldv_page_size"] = max(5, min(50, current["tldv_page_size"]))
    current["tldv_max_pages"] = max(1, min(10, current["tldv_max_pages"]))
    current["email_sync_interval_seconds"] = max(60, min(3600, current["email_sync_interval_seconds"]))
    current["deal_health_hour"] = max(0, min(23, current["deal_health_hour"]))
    # Write only the keys this form edits. Writing `current` back whole would
    # also restore the report blocks and the tl;dv cursor as they were when
    # this request read them.
    await merge_sync_settings_keys(session, {key: current[key] for key in updates})
    await session.commit()
    await session.refresh(row)
    return _normalized_sync_schedule(row.sync_schedule_settings)


@router.get("/sales-report", response_model=SalesReportSettingsRead)
async def get_sales_report_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _sales_report_settings_from_sync(row.sync_schedule_settings)


@router.patch("/sales-report", response_model=SalesReportSettingsRead)
async def update_sales_report_settings(
    body: SalesReportSettingsUpdate,
    session: DBSession,
    current_user: CurrentUser,
):
    await require_workspace_permission(session, current_user, "manage_reports")
    return await _update_sales_report_settings_block(body, session, key="sales_report")


@router.get("/sales-report/india", response_model=SalesReportSettingsRead)
async def get_india_sales_report_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _sales_report_settings_from_sync(
        row.sync_schedule_settings,
        key="india_sales_report",
        defaults=INDIA_DEFAULT_SALES_REPORT_SETTINGS,
    )


@router.patch("/sales-report/india", response_model=SalesReportSettingsRead)
async def update_india_sales_report_settings(
    body: SalesReportSettingsUpdate,
    session: DBSession,
    current_user: CurrentUser,
):
    await require_workspace_permission(session, current_user, "manage_reports")
    return await _update_sales_report_settings_block(
        body,
        session,
        key="india_sales_report",
        defaults=INDIA_DEFAULT_SALES_REPORT_SETTINGS,
    )


def _weekly_digest_settings_from_sync(value: dict | None) -> WeeklyDigestSettingsRead:
    raw = value.get(WEEKLY_DIGEST_CONFIG_KEY) if isinstance(value, dict) else None
    return WeeklyDigestSettingsRead(**normalize_weekly_digest_settings(raw if isinstance(raw, dict) else None))


@router.get("/weekly-digest", response_model=WeeklyDigestSettingsRead)
async def get_weekly_digest_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _weekly_digest_settings_from_sync(row.sync_schedule_settings)


@router.patch("/weekly-digest", response_model=WeeklyDigestSettingsRead)
async def update_weekly_digest_settings(body: WeeklyDigestSettingsUpdate, session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    raw = (row.sync_schedule_settings or {}).get(WEEKLY_DIGEST_CONFIG_KEY)
    current = normalize_weekly_digest_settings(raw if isinstance(raw, dict) else None)
    updates = body.model_dump(exclude_unset=True)
    # Same dedup-reset rule as the daily pod reports: only clear "already sent
    # this week" bookkeeping when a schedule value actually changes, not on
    # every unrelated save (recipient tweak, enabled toggle).
    schedule_keys = {"send_timezone", "send_hour", "send_minute", "send_days"}
    reset: dict = {}
    if any(key in updates and updates[key] != current.get(key) for key in schedule_keys):
        reset = report_schedule_reset(())
    current.update(reset)
    current.update(updates)
    normalized = normalize_weekly_digest_settings(current)
    await merge_sync_settings_block(session, WEEKLY_DIGEST_CONFIG_KEY, {**report_config_fields(normalized), **reset})
    await session.commit()
    return WeeklyDigestSettingsRead(**normalized)


def _team_activity_report_settings_from_sync(value: dict | None) -> TeamActivityReportSettingsRead:
    raw = value.get(TEAM_ACTIVITY_REPORT_CONFIG_KEY) if isinstance(value, dict) else None
    return TeamActivityReportSettingsRead(**normalize_team_activity_report_settings(raw if isinstance(raw, dict) else None))


@router.get("/team-activity-report", response_model=TeamActivityReportSettingsRead)
async def get_team_activity_report_settings(session: DBSession, _user: CurrentUser):
    row = await _get_or_create(session)
    return _team_activity_report_settings_from_sync(row.sync_schedule_settings)


@router.patch("/team-activity-report", response_model=TeamActivityReportSettingsRead)
async def update_team_activity_report_settings(
    body: TeamActivityReportSettingsUpdate, session: DBSession, _admin: AdminUser
):
    row = await _get_or_create(session)
    raw = (row.sync_schedule_settings or {}).get(TEAM_ACTIVITY_REPORT_CONFIG_KEY)
    current = normalize_team_activity_report_settings(raw if isinstance(raw, dict) else None)
    updates = body.model_dump(exclude_unset=True)
    # Same dedup-reset rule as the weekly digest: only clear "already sent
    # this week" bookkeeping when a schedule value actually changes.
    schedule_keys = {"send_timezone", "send_hour", "send_minute", "send_days"}
    reset: dict = {}
    if any(key in updates and updates[key] != current.get(key) for key in schedule_keys):
        reset = report_schedule_reset(())
    current.update(reset)
    current.update(updates)
    normalized = normalize_team_activity_report_settings(current)
    await merge_sync_settings_block(
        session, TEAM_ACTIVITY_REPORT_CONFIG_KEY, {**report_config_fields(normalized), **reset}
    )
    await session.commit()
    return TeamActivityReportSettingsRead(**normalized)


@router.post("/team-activity-report/send-test", response_model=dict)
async def send_test_team_activity_report(session: DBSession, current_user: CurrentUser):
    """Send an on-demand copy of the team activity report to the calling
    user only — does not touch the per-week dedup key, so the real Monday
    scheduled send still goes out normally afterward."""
    from app.services.team_activity_report import send_team_activity_report_email, team_activity_report_period

    report_settings = await load_team_activity_report_settings(session)
    period_start, period_end = team_activity_report_period(report_settings=report_settings)
    report = await send_team_activity_report_email(
        session, period_start, period_end,
        recipients=[current_user.email],
        report_settings=report_settings,
    )
    return {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "send_results": report.send_results,
    }


@router.post("/sync-schedule/tldv-now", response_model=dict)
async def trigger_tldv_sync_now(_admin: AdminUser):
    from app.tasks.tldv_sync import sync_tldv_meetings
    sync_tldv_meetings.delay()
    return {"status": "queued"}


@router.post("/sync-schedule/tldv-stop", response_model=dict)
async def stop_tldv_sync(session: DBSession, _admin: AdminUser):
    await _get_or_create(session)
    await merge_sync_settings_keys(session, {"tldv_sync_enabled": False})
    await session.commit()
    return {"status": "stopped", "tldv_sync_enabled": False}


@router.get("/prospect-visibility", response_model=ProspectVisibilityRead)
async def get_prospect_visibility(session: DBSession, _admin: AdminUser):
    """User ids of non-admins granted 'see all prospects' access (admin only)."""
    row = await _get_or_create(session)
    return ProspectVisibilityRead(user_ids=[str(uid) for uid in (row.prospect_view_all_user_ids or [])])


@router.put("/prospect-visibility", response_model=ProspectVisibilityRead)
async def update_prospect_visibility(body: ProspectVisibilityUpdate, session: DBSession, _admin: AdminUser):
    """Set the full list of non-admins allowed to see ALL prospects (admin only).

    Stores an explicit allowlist of user ids; everyone else falls back to the
    default own+unassigned scope. Empty list clears all grants.
    """
    row = await _get_or_create(session)
    ids = list(dict.fromkeys(str(uid).strip() for uid in body.user_ids if str(uid).strip()))
    row.prospect_view_all_user_ids = ids or None
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return ProspectVisibilityRead(user_ids=[str(uid) for uid in (row.prospect_view_all_user_ids or [])])


@router.get("/deal-visibility", response_model=DealVisibilityRead)
async def get_deal_visibility(session: DBSession, _admin: AdminUser):
    """User ids of non-admins granted 'see all deals' access (admin only)."""
    row = await _get_or_create(session)
    return DealVisibilityRead(user_ids=[str(uid) for uid in (row.deal_view_all_user_ids or [])])


@router.put("/deal-visibility", response_model=DealVisibilityRead)
async def update_deal_visibility(body: DealVisibilityUpdate, session: DBSession, _admin: AdminUser):
    """Set the full list of non-admins allowed to see every deal."""
    row = await _get_or_create(session)
    ids = list(dict.fromkeys(str(uid).strip() for uid in body.user_ids if str(uid).strip()))
    row.deal_view_all_user_ids = ids or None
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return DealVisibilityRead(user_ids=[str(uid) for uid in (row.deal_view_all_user_ids or [])])


@router.get("/sales-analytics-roster", response_model=SalesAnalyticsRosterRead)
async def get_sales_analytics_roster(session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    return await _normalized_sales_analytics_roster(session, row)


@router.patch("/sales-analytics-roster", response_model=SalesAnalyticsRosterRead)
async def update_sales_analytics_roster(body: SalesAnalyticsRosterUpdate, session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    active_user_rows = (
        await session.execute(sm_select(User.id).where(User.is_active == True))  # noqa: E712
    ).all()
    active_ids = {str(user.id) for user in active_user_rows}
    ids = []
    seen = set()
    for value in body.user_ids:
        user_id = str(value or "").strip()
        if user_id in active_ids and user_id not in seen:
            ids.append(user_id)
            seen.add(user_id)

    current = {
        **build_default_analytics_settings(),
        **(row.analytics_settings or {}),
    }
    current["sales_analytics_user_ids"] = ids
    current["sales_analytics_default_emails"] = _sales_analytics_default_emails(current)
    current["sales_analytics_roster_configured"] = True
    row.analytics_settings = current
    session.add(row)
    await session.commit()
    await session.refresh(row)
    try:
        from app.api.v1.endpoints.analytics import _dashboard_cache_clear

        _dashboard_cache_clear()
    except Exception:
        pass
    return await _normalized_sales_analytics_roster(session, row)


# The connect-url endpoints take DirectAdminUser: a view-as token must not
# mint OAuth state. Each state is single-use and, where the SPA and API share an
# origin, bound to this browser by the cookie set on the response (see
# consume_connect_state in the callback below).
@router.get("/report-sender", response_model=ReportSenderSettingsRead)
async def get_report_sender_settings(session: DBSession, _user: CurrentUser):
    return await _report_sender_status(session)


@router.patch("/report-sender", response_model=ReportSenderSettingsRead)
async def update_report_sender_settings(body: ReportSenderSettingsUpdate, session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    row.report_sender_email = body.sender_email.strip().lower()
    session.add(row)
    await session.commit()
    return await _report_sender_status(session)


@router.get("/report-sender/google/connect-url", response_model=GmailConnectUrlRead)
async def get_report_sender_connect_url(admin: DirectAdminUser, session: DBSession, response: Response):
    if not settings.gmail_client_id or not settings.gmail_client_secret:
        raise UnauthorizedError("Gmail OAuth is not configured. Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET.")

    row = await _get_or_create(session)
    if not row.report_sender_email:
        raise ForbiddenError("Set the report sender email before connecting Gmail.")

    state, browser_nonce = new_connect_state(str(admin.id), flow="report_sender")
    set_connect_cookie(response, browser_nonce)
    return GmailConnectUrlRead(url=build_gmail_connect_url(state, scopes=f"{GOOGLE_EMAIL_SCOPE} {GMAIL_SEND_SCOPE}"))


@router.get("/zippy-calendar/google/connect-url", response_model=GmailConnectUrlRead)
async def get_zippy_calendar_connect_url(admin: DirectAdminUser, _session: DBSession, response: Response):
    """Admin-only: get the OAuth URL to connect zippy@beacon.li's calendar.
    Used by the daily AE meeting reminder Celery task to fetch tomorrow's meetings.
    """
    if not settings.gmail_client_id or not settings.gmail_client_secret:
        raise UnauthorizedError("Gmail OAuth is not configured. Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET.")
    state, browser_nonce = new_connect_state(str(admin.id), flow="zippy_calendar")
    set_connect_cookie(response, browser_nonce)
    return GmailConnectUrlRead(url=build_gmail_connect_url(state, scopes=CALENDAR_SCOPE))


@router.get("/email-sync/google/callback")
async def gmail_callback(
    request: Request,
    session: DBSession,
    code: str = Query(...),
    state: str = Query(...),
):
    # Burned here before Google is contacted: a replayed state, or (where
    # binding is on) one minted for a different browser, never reaches the
    # code exchange or attaches a mailbox to anyone.
    payload = await consume_connect_state(state, browser_nonce=request.cookies.get(CONNECT_COOKIE))
    if not payload:
        return RedirectResponse(f"{settings.FRONTEND_URL}/settings?gmail=error")
    flow = str(payload.get("flow") or "").lower()
    # The shared Zippy inbox is retired (2026-10-27): a state minted for it
    # before then attaches nothing.
    if flow not in {"personal", "report_sender", "zippy_calendar"}:
        return RedirectResponse(f"{settings.FRONTEND_URL}/settings?gmail=error")
    if flow == "report_sender":
        failure_query = "report_sender=error"
    elif flow == "zippy_calendar":
        failure_query = "zippy_calendar=error"
    else:
        failure_query = "gmail=error"

    try:
        gmail_info = await exchange_gmail_code(code)
    except Exception:
        if flow == "personal":
            user_id = payload.get("sub")
            if user_id:
                result = await session.execute(
                    primary_connection_stmt(UUID(user_id))
                )
                connection = result.scalars().first()
                if connection:
                    connection.last_error = "Failed to complete Gmail OAuth exchange"
                    connection.updated_at = datetime.utcnow()
                    session.add(connection)
                    await session.commit()
        else:
            row = await _get_or_create(session)
            if flow == "report_sender":
                row.report_sender_last_error = "Failed to complete Gmail OAuth exchange"
            else:
                row.zippy_calendar_last_error = "Failed to complete Gmail OAuth exchange"
            session.add(row)
            await session.commit()
        return RedirectResponse(f"{settings.FRONTEND_URL}/settings?{failure_query}")

    if flow == "personal":
        user_id = payload.get("sub")
        if not user_id:
            return RedirectResponse(f"{settings.FRONTEND_URL}/settings?gmail=error")

        # Upsert by (user_id, email_address): connecting an additional mailbox
        # must ADD it, not overwrite the rep's existing inbox. Mirrors the
        # personal-email-sync callback.
        _addr = (gmail_info["email_address"] or "").strip().lower()
        result = await session.execute(
            connection_for_mailbox_stmt(UUID(user_id), _addr)
        )
        connection = result.scalars().first()
        if connection:
            connection.email_address = _addr
            connection.token_data = gmail_info["token_data"]
            connection.is_active = True
            connection.backfill_completed = False
            connection.last_sync_epoch = None
            connection.last_error = None
            connection.connected_at = datetime.utcnow()
            connection.updated_at = datetime.utcnow()
        else:
            connection = UserEmailConnection(
                user_id=UUID(user_id),
                email_address=gmail_info["email_address"],
                token_data=gmail_info["token_data"],
                connected_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )

        session.add(connection)
        await session.commit()
        await session.refresh(connection)

        from app.tasks.personal_email_sync import sync_personal_inbox

        sync_personal_inbox.delay(str(connection.id))
        # And look for its outreach aliases, listed as found until the rep turns one on.
        from app.tasks.outreach_aliases import find_aliases

        find_aliases.delay(str(connection.user_id))
        query = urlencode({"gmail_connected": "1", "email": gmail_info["email_address"]})
        return RedirectResponse(f"{settings.FRONTEND_URL}/settings?{query}")

    if flow == "report_sender":
        row = await _get_or_create(session)
        row.report_sender_connected_email = gmail_info["email_address"]
        row.report_sender_token_data = gmail_info["token_data"]
        row.report_sender_connected_at = datetime.utcnow()
        if not row.report_sender_email:
            row.report_sender_email = gmail_info["email_address"]
        if row.report_sender_email.lower() != str(gmail_info["email_address"] or "").lower():
            row.report_sender_last_error = (
                f"Connected {gmail_info['email_address']}, but configured sender is {row.report_sender_email}. "
                "Reconnect with the configured mailbox or update the sender email."
            )
        elif not _has_scope(row.report_sender_token_data, GMAIL_SEND_SCOPE):
            row.report_sender_last_error = "Connected mailbox is missing Gmail send permission. Reconnect report sender."
        else:
            row.report_sender_last_error = None
        session.add(row)
        await session.commit()
        query = urlencode({"report_sender": "connected", "email": gmail_info["email_address"]})
        return RedirectResponse(f"{settings.FRONTEND_URL}/settings?{query}")

    row = await _get_or_create(session)
    row.zippy_calendar_connected_email = gmail_info["email_address"]
    row.zippy_calendar_token_data = gmail_info["token_data"]
    row.zippy_calendar_connected_at = datetime.utcnow()
    row.zippy_calendar_last_error = None
    session.add(row)
    await session.commit()
    query = urlencode({"zippy_calendar": "connected", "email": gmail_info["email_address"]})
    return RedirectResponse(f"{settings.FRONTEND_URL}/settings?{query}")


@router.delete("/report-sender/google")
async def disconnect_report_sender(session: DBSession, _admin: AdminUser):
    row = await _get_or_create(session)
    row.report_sender_connected_email = None
    row.report_sender_connected_at = None
    row.report_sender_token_data = None
    row.report_sender_last_error = None
    session.add(row)
    await session.commit()
    return {"status": "disconnected"}
