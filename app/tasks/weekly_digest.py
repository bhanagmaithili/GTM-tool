import logging
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from app.celery_app import celery_app
from app.tasks.report_runner import run_report_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.weekly_digest.send_weekly_digest")
def send_weekly_digest(
    period_start: str | None = None,
    period_end: str | None = None,
    recipients: list[str] | None = None,
) -> dict:
    """Send the scheduled weekly CRM activity digest by email. Fires every 15
    min via Beat and self-gates on its own config block (weekly_digest):
    enabled flag, send_days (Monday only), send time, and a dedup key so a
    given week's digest goes out exactly once."""
    return run_report_task(
        "report:weekly_digest",
        not period_start and not period_end and recipients is None,
        _async_send_weekly_digest(period_start, period_end, recipients),
    )


async def _async_send_weekly_digest(
    period_start: str | None = None,
    period_end: str | None = None,
    recipients: list[str] | None = None,
    *,
    now: datetime | None = None,
) -> dict:
    from app.database import task_session
    from app.config import settings

    from app.services.report_delivery import run_scheduled_send
    from app.services.weekly_digest import (
        WEEKDAY_TO_KEY,
        WEEKLY_DIGEST_CONFIG_KEY,
        _resolve_digest_recipients,
        is_production_environment,
        load_weekly_digest_settings,
        send_weekly_digest_email,
        weekly_digest_period,
    )

    parsed_start = date.fromisoformat(period_start) if period_start else None
    parsed_end = date.fromisoformat(period_end) if period_end else None
    scheduled_call = not parsed_start and not parsed_end and recipients is None
    now = now or datetime.now(timezone.utc)

    async with task_session() as session:
        digest_settings = await load_weekly_digest_settings(session)

        if not scheduled_call:
            # Admin/ad-hoc run: send exactly what was asked, no bookkeeping.
            resolved_start = parsed_start or weekly_digest_period(digest_settings=digest_settings)[0]
            resolved_end = parsed_end or weekly_digest_period(digest_settings=digest_settings)[1]
            digest = await send_weekly_digest_email(
                session,
                resolved_start,
                resolved_end,
                recipients=recipients,
                digest_settings=digest_settings,
            )
            send_results = digest.send_results or []
            all_sent = bool(send_results) and all(r.get("status") == "sent" for r in send_results)
            return {
                "status": "completed" if all_sent else ("partial_failure" if send_results else "no_recipients"),
                "period_start": resolved_start.isoformat(),
                "period_end": resolved_end.isoformat(),
                "recipients": digest.recipients,
                "send_results": send_results,
                "failed_recipients": [r.get("to") for r in send_results if r.get("status") != "sent" and r.get("to")],
            }

        if not digest_settings["enabled"]:
            return {"status": "skipped", "reason": "disabled"}

        send_tz = ZoneInfo(digest_settings["send_timezone"])
        local_now = now.astimezone(send_tz)
        day_key = WEEKDAY_TO_KEY[local_now.weekday()]
        if day_key not in digest_settings["send_days"]:
            return {
                "status": "skipped",
                "reason": "not_a_send_day",
                "local_date": local_now.date().isoformat(),
                "day": day_key,
            }

        due_at = datetime.combine(
            local_now.date(),
            time(digest_settings["send_hour"], digest_settings["send_minute"]),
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
            and not digest_settings["nonprod_scheduled_enabled"]
        ):
            return {
                "status": "skipped",
                "reason": "nonprod_scheduled_sends_disabled",
                "local_date": local_now.date().isoformat(),
            }

        resolved_start, resolved_end = weekly_digest_period(now, digest_settings)
        intended, _blocked = _resolve_digest_recipients(None, digest_settings)

        async def _send(pending: list[str], on_result) -> list[dict]:
            digest = await send_weekly_digest_email(
                session,
                resolved_start,
                resolved_end,
                recipients=pending,
                digest_settings=digest_settings,
                on_result=on_result,
            )
            return digest.send_results or []

        outcome = await run_scheduled_send(
            session,
            block_key=WEEKLY_DIGEST_CONFIG_KEY,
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
