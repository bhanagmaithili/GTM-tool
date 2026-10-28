"""Settings → Reports for the rebuilt reports: which version each scheduled email is, the pod
rosters, and previews of the rebuilt emails for any period. Sending stays with the classic jobs,
which ask hooks.py for the rebuilt email once a report is switched."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.reports import activity_report, hooks, layouts, pod_report
from gtm.modules.reports import settings as report_settings
from gtm.modules.reports.periods import PeriodType, period
from gtm.modules.reports.schemas import (
    ActivityPreview, DigestPreview, EngineChange, PodKey, PodMember, PodPreview, PodRoster, PodRosterChange, ReportEmail, ReportKey,
    ReportSettingsView, ReportSwitch,
)  # fmt: skip
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/reports", tags=["reports"])


def _manage(actor: Actor) -> None:
    if not actor.can("manage_reports"):
        raise Forbidden("Previewing and switching reports is for admins and roles that can manage reports.")


async def _view(session: DbSession, actor: Actor) -> ReportSettingsView:
    row = await report_settings.record(session)
    switches = []
    for key, name in report_settings.REPORTS.items():
        engine, since = report_settings.engine_of(row, key)
        until = since + timedelta(days=report_settings.WHAT_CHANGED_DAYS - 1) if engine == "new" and since else None
        switches.append(ReportSwitch(key=key, name=name, engine=engine, since=since, notes_until=until))
    pods = []
    for key in ("us", "india"):
        label, members = await report_settings.roster(session, key)
        pods.append(PodRoster(key=key, label=label, members=[PodMember(email=m.email, user_id=m.user_id, name=m.name, on_call_report=m.on_call_report) for m in members]))
    return ReportSettingsView(reports=switches, pods=pods, can_manage=actor.can("manage_reports"))


@router.get("/settings", response_model=ReportSettingsView)
async def get_report_settings(session: DbSession, actor: CurrentActor) -> ReportSettingsView:
    return await _view(session, actor)


@router.put("/settings/engines/{report}", response_model=ReportSettingsView)
async def set_report_engine(report: ReportKey, body: EngineChange, session: DbSession, actor: CurrentActor) -> ReportSettingsView:
    """Send the rebuilt version of a scheduled report, or go back to the classic one."""
    _manage(actor)
    await report_settings.set_engine(session, actor.user_id, report, body.engine)
    return await _view(session, actor)


@router.put("/settings/pods/{pod}", response_model=ReportSettingsView)
async def save_pod_roster(pod: PodKey, body: PodRosterChange, session: DbSession, actor: CurrentActor) -> ReportSettingsView:
    """Who the rebuilt pod report lists, by work address. The classic report keeps its own list."""
    _manage(actor)
    bad = [e for e in body.emails if "@" not in e.strip() or " " in e.strip()]
    if bad:
        raise Unprocessable(f"These aren't email addresses: {', '.join(bad)}.")
    await report_settings.set_pod(session, actor.user_id, pod, body.label, body.emails, body.call_report_skip)
    return await _view(session, actor)


def _period(kind: PeriodType, day: date, start: date | None, end: date | None):
    try:
        return period(kind, day, start, end)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc


@router.get("/pods/{pod}/preview", response_model=PodPreview)
async def preview_pod_report(
    pod: PodKey, session: DbSession, actor: CurrentActor, type: PeriodType = "daily",
    day: Annotated[date | None, Query(alias="date", description="The last sales day it covers; the latest finished one by default.")] = None,
    start: date | None = None, end: date | None = None,
) -> PodPreview:  # fmt: skip
    """The rebuilt pod email for a period, exactly as it would go out. Nothing is sent or changed."""
    _manage(actor)
    target_day = day or (await pod_report.clock(session, pod)).latest_day(utc_now_naive())
    report = await pod_report.build(session, pod, _period(type, target_day, start, end))
    row = await report_settings.record(session)
    mail = layouts.pod_email(report, await report_settings.targets(session), notes=report_settings.notes_due(row, pod, datetime.now(UTC).date()))
    return PodPreview(report=report, email=ReportEmail(subject=mail.subject, html=mail.html, text=mail.text))


@router.get("/activity/preview", response_model=ActivityPreview)
async def preview_activity_report(
    session: DbSession, actor: CurrentActor,
    start: Annotated[date | None, Query(description="First day; Monday of last week by default.")] = None,
    end: Annotated[date | None, Query(description="Last day; the Sunday after the start by default.")] = None,
) -> ActivityPreview:  # fmt: skip
    """The rebuilt team activity email for a week (or any days), as it would go out."""
    _manage(actor)
    first, last = activity_report.default_week(datetime.now(UTC).date()) if start is None else (start, end or start + timedelta(days=6))
    if last < first:
        raise Unprocessable("The start must be on or before the end.")
    return await hooks.activity_preview(session, first, last)


@router.get("/digest/preview", response_model=DigestPreview)
async def preview_digest(
    session: DbSession, actor: CurrentActor,
    start: Annotated[date | None, Query(description="First day; seven days ago by default.")] = None,
    end: Annotated[date | None, Query(description="Last day; yesterday by default.")] = None,
) -> DigestPreview:  # fmt: skip
    """The rebuilt weekly CRM digest for a week (or any days), as it would go out."""
    _manage(actor)
    first, last = activity_report.default_week(datetime.now(UTC).date()) if start is None else (start, end or start + timedelta(days=6))
    if last < first:
        raise Unprocessable("The start must be on or before the end.")
    return await hooks.digest_preview(session, first, last)
