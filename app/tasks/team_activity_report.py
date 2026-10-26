import logging
from datetime import date, datetime, time, timezone

from zoneinfo import ZoneInfo

from app.celery_app import celery_app
from app.tasks.report_runner import run_report_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.team_activity_report.send_team_activity_report")
def send_team_activity_report(
    period_start: str | None = None,
    period_end: str | None = None,
    recipients: list[str] | None = None,
) -> dict:
    """Send the scheduled weekly Calls/Email/LinkedIn team activity report.
    Fires every 15 min via Beat and self-gates on its own config block
    (team_activity_report): enabled flag, send_days (Monday only), send
    time, and a per-week dedup key so a given week's report goes out
    exactly once. Same pattern as app.tasks.weekly_digest."""
    return run_report_task(
        "report:team_activity_report",
        not period_start and not period_end and recipients is None,
        _async_send_team_activity_report(period_start, period_end, recipients),
    )


async def _async_send_team_activity_report(
    period_start: str | None = None,
    period_end: str | None = None,
    recipients: list[str] | None = None,
    *,
    now: datetime | None = None,
) -> dict:
    from app.database import task_session
    from app.config import settings

    from app.services.report_delivery import run_scheduled_send
    from app.services.weekly_digest import is_production_environment
    from app.services.team_activity_report import (
        TEAM_ACTIVITY_REPORT_CONFIG_KEY,
        WEEKDAY_TO_KEY,
        _resolve_report_recipients,
        load_team_activity_report_settings,
        send_team_activity_report_email,
        team_activity_report_period,
    )

    parsed_start = date.fromisoformat(period_start) if period_start else None
    parsed_end = date.fromisoformat(period_end) if period_end else None
    scheduled_call = not parsed_start and not parsed_end and recipients is None
    now = now or datetime.now(timezone.utc)

    async with task_session() as session:
        report_settings = await load_team_activity_report_settings(session)

        if not scheduled_call:
            # Admin/ad-hoc run: send exactly what was asked, no bookkeeping.
            resolved_start = parsed_start or team_activity_report_period(report_settings=report_settings)[0]
            resolved_end = parsed_end or team_activity_report_period(report_settings=report_settings)[1]
            report = await send_team_activity_report_email(
                session,
                resolved_start,
                resolved_end,
                recipients=recipients,
                report_settings=report_settings,
            )
            send_results = report.send_results or []
            all_sent = bool(send_results) and all(r.get("status") == "sent" for r in send_results)
            return {
                "status": "completed" if all_sent else ("partial_failure" if send_results else "no_recipients"),
                "period_start": resolved_start.isoformat(),
                "period_end": resolved_end.isoformat(),
                "recipients": report.recipients,
                "send_results": send_results,
                "failed_recipients": [r.get("to") for r in send_results if r.get("status") != "sent" and r.get("to")],
            }

        if not report_settings["enabled"]:
            return {"status": "skipped", "reason": "disabled"}

        send_tz = ZoneInfo(report_settings["send_timezone"])
        local_now = now.astimezone(send_tz)
        day_key = WEEKDAY_TO_KEY[local_now.weekday()]
        if day_key not in report_settings["send_days"]:
            return {
                "status": "skipped",
                "reason": "not_a_send_day",
                "local_date": local_now.date().isoformat(),
                "day": day_key,
            }

        due_at = datetime.combine(
            local_now.date(),
            time(report_settings["send_hour"], report_settings["send_minute"]),
            tzinfo=send_tz,
        )
        if now < due_at.astimezone(timezone.utc):
            return {
                "status": "skipped",
                "reason": "before_send_time",
                "local_time": local_now.isoformat(),
                "due_at": due_at.isoformat(),
            }

        if (
            not is_production_environment()
            and not settings.SALES_REPORT_ENABLE_NONPROD_SCHEDULED_SENDS
            and not report_settings["nonprod_scheduled_enabled"]
        ):
            return {
                "status": "skipped",
                "reason": "nonprod_scheduled_sends_disabled",
                "local_date": local_now.date().isoformat(),
            }

        resolved_start, resolved_end = team_activity_report_period(now, report_settings)
        intended, _blocked = _resolve_report_recipients(None, report_settings)

        async def _send(pending: list[str], on_result) -> list[dict]:
            report = await send_team_activity_report_email(
                session,
                resolved_start,
                resolved_end,
                recipients=pending,
                report_settings=report_settings,
                on_result=on_result,
            )
            return report.send_results or []

        # The claim is taken BEFORE sending and every writer of the settings
        # blob now merges only its own keys, so RecoTap's 04:00 UTC pull (which
        # held a stale copy of the blob for minutes) can no longer erase it —
        # the 2026-10-05 double send.
        outcome = await run_scheduled_send(
            session,
            block_key=TEAM_ACTIVITY_REPORT_CONFIG_KEY,
            slot="",
            send_key=local_now.date().isoformat(),
            now=now,
            intended_recipients=intended,
            send=_send,
        )
        return {
            "period_start": resolved_start.isoformat(),
            "period_end": resolved_end.isoformat(),
            **outcome,
        }
