import logging
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from app.celery_app import celery_app
from app.tasks.report_runner import run_report_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.sales_reports.send_us_pod_call_report")
def send_us_pod_call_report(
    report_date: str | None = None,
    report_type: str = "auto",
    recipients: list[str] | None = None,
) -> dict:
    """Send the scheduled US pod call report by email."""
    return run_report_task(
        "report:sales_report",
        not report_date and recipients is None and report_type == "auto",
        _async_send_us_pod_call_report(report_date, report_type, recipients),
    )


@celery_app.task(name="app.tasks.sales_reports.send_india_pod_call_report")
def send_india_pod_call_report(
    report_date: str | None = None,
    report_type: str = "auto",
    recipients: list[str] | None = None,
) -> dict:
    """Send the scheduled India pod call report — same report machinery as the
    US pod, pointed at the India roster + its own config block / schedule."""
    from app.services.us_pod_call_report import (
        INDIA_POD_REPS,
        INDIA_DEFAULT_SALES_REPORT_SETTINGS,
    )
    return run_report_task(
        "report:india_sales_report",
        not report_date and recipients is None and report_type == "auto",
        _async_send_us_pod_call_report(
            report_date,
            report_type,
            recipients,
            config_key="india_sales_report",
            config_defaults=INDIA_DEFAULT_SALES_REPORT_SETTINGS,
            reps=INDIA_POD_REPS,
            pod_label="India Pod",
        ),
    )


async def _async_send_us_pod_call_report(
    report_date: str | None = None,
    report_type: str = "auto",
    recipients: list[str] | None = None,
    *,
    config_key: str = "sales_report",
    config_defaults: dict | None = None,
    reps: list[dict] | None = None,
    pod_label: str = "US Pod",
    now: datetime | None = None,
) -> dict:
    # Local imports so module load doesn't bind the shared engine to whatever
    # loop happens to be active at Celery worker import time. We deliberately
    # use `task_session()` (NullPool, one-shot engine) instead of the shared
    # `AsyncSessionLocal` to be provably loop-safe across Celery task
    # invocations — see app/database.py docstring.
    from app.database import task_session
    from app.config import settings
    from app.services.report_delivery import run_scheduled_send
    from app.services.us_pod_call_report import (
        WEEKDAY_TO_KEY,
        _resolve_report_recipients,
        combined_recipients,
        current_report_local_date,
        default_report_date,
        is_production_environment,
        load_sales_report_settings,
        merges_india,
        scheduled_report_type,
        send_us_pod_call_report_email,
    )

    parsed_date = date.fromisoformat(report_date) if report_date else None
    now = now or datetime.now(timezone.utc)

    async with task_session() as session:
        report_settings = await load_sales_report_settings(session, key=config_key, defaults=config_defaults)
        resolved_report_type = (
            scheduled_report_type(now, report_settings=report_settings) if report_type == "auto" else report_type
        )
        scheduled_call = not parsed_date and recipients is None and report_type == "auto"

        if not scheduled_call:
            # Admin/ad-hoc run: send exactly what was asked, no bookkeeping.
            report = await send_us_pod_call_report_email(
                session,
                parsed_date,
                report_type=resolved_report_type,
                recipients=recipients,
                reps=reps,
                config_key=config_key,
                config_defaults=config_defaults,
                pod_label=pod_label,
            )
            send_results = report.get("send_results", []) or []
            all_sent = bool(send_results) and all(r.get("status") == "sent" for r in send_results)
            return {
                "status": "completed" if all_sent else ("partial_failure" if send_results else "no_recipients"),
                "results": [{
                    "report_type": resolved_report_type,
                    "report_date": report.get("report_date"),
                    "period_start": report.get("period_start"),
                    "period_end": report.get("period_end"),
                    "recipients": report.get("recipients"),
                    "send_results": send_results,
                    "failed_recipients": [
                        r.get("to") for r in send_results if r.get("status") != "sent" and r.get("to")
                    ],
                }],
            }

        if not report_settings["enabled"]:
            return {"status": "skipped", "reason": "disabled"}

        if config_key == "india_sales_report":
            # While the US pod's email carries the India section (Settings → Reports), the India pod sends nothing of its own: one email, on the US timings.
            us_settings = await load_sales_report_settings(session, key="sales_report")
            if await merges_india(session, us_settings):
                return {"status": "skipped", "reason": "included_in_us_report"}

        send_tz = ZoneInfo(report_settings["send_timezone"])
        local_now = now.astimezone(send_tz)
        day_key = WEEKDAY_TO_KEY[local_now.weekday()]
        if day_key not in report_settings["send_days"]:
            return {
                "status": "skipped",
                "reason": "not_a_report_day",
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

        # On the weekly day we may need to fire BOTH the daily (for the
        # prior weekday) AND the weekly (Mon-Fri summary). Each is its own
        # report slot with its own send key, claim and delivery progress, so
        # one can neither block nor clear the other.
        types_to_send: list[str] = [resolved_report_type]
        if (
            resolved_report_type == "weekly"
            and report_settings.get("weekly_day_also_sends_daily", True)
        ):
            # Daily first so reps read Thursday's recap before the week
            # summary; matches inbox-order expectations.
            types_to_send = ["daily", "weekly"]

        def _key_for(rtype: str) -> str:
            return f"{local_now.date().isoformat()}:{rtype}:{report_settings['send_timezone']}:{report_settings['send_hour']:02d}:{report_settings['send_minute']:02d}"

        # NOTE: we deliberately do NOT skip based on the *send* day being a
        # weekend. The pod sends from IST but reports US/Chicago activity, so
        # Friday's US data is delivered on Saturday (IST). The real weekend
        # guard is per *report period* (below): a report whose covered day is
        # Sat/Sun US is the one that should be suppressed.
        report_period_date = default_report_date(now, report_settings=report_settings)
        if report_settings["skip_weekends"] and report_period_date.weekday() >= 5:
            return {
                "status": "skipped",
                "reason": "report_period_weekend",
                "local_date": current_report_local_date(now, report_settings=report_settings).isoformat(),
                "report_date": report_period_date.isoformat(),
                "report_type": resolved_report_type,
            }
        if (
            not is_production_environment()
            and not settings.SALES_REPORT_ENABLE_NONPROD_SCHEDULED_SENDS
            and not report_settings["nonprod_scheduled_enabled"]
        ):
            return {
                "status": "skipped",
                "reason": "nonprod_scheduled_reports_disabled",
                "local_date": current_report_local_date(now, report_settings=report_settings).isoformat(),
                "report_type": resolved_report_type,
            }

        # Who a scheduled send is for: the configured list in production, the
        # non-prod allowlist anywhere else — the same resolution an unattended
        # send has always used, never the real list outside production.
        intended, _blocked = _resolve_report_recipients(None, report_settings)
        if config_key == "sales_report" and await merges_india(session, report_settings):
            intended = await combined_recipients(session, report_settings)  # both pods' lists, each person once

        per_type_results: list[dict] = []
        for rtype in types_to_send:
            send_key = _key_for(rtype)
            built: dict = {}

            async def _send(pending: list[str], on_result, rtype: str = rtype, built: dict = built) -> list[dict]:
                report = await send_us_pod_call_report_email(
                    session,
                    None,
                    report_type=rtype,
                    recipients=pending,
                    reps=reps,
                    config_key=config_key,
                    config_defaults=config_defaults,
                    pod_label=pod_label,
                    on_result=on_result,
                )
                built.update(report)
                return report.get("send_results", []) or []

            outcome = await run_scheduled_send(
                session,
                block_key=config_key,
                slot=rtype,
                send_key=send_key,
                now=now,
                intended_recipients=intended,
                send=_send,
                # The Settings page still reads the single legacy key.
                extra_done_fields={"last_scheduled_send_key": send_key},
            )
            per_type_results.append({
                "report_type": rtype,
                "report_date": built.get("report_date"),
                "period_start": built.get("period_start"),
                "period_end": built.get("period_end"),
                **outcome,
            })

        # Roll up to one top-level status. A type that is still missing
        # recipients is a failure job health must see, even when the other
        # type on the weekly day went out cleanly.
        statuses = {r.get("status") for r in per_type_results}
        if "partial_failure" in statuses:
            status = "partial_failure"
        elif "completed" in statuses:
            status = "completed"
        else:
            status = "skipped"
        return {"status": status, "results": per_type_results}
