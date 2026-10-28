"""One Gmail delivery loop for every scheduled report.

The pod call reports, the weekly digest and the team activity report each had
their own copy of this loop. It owns three rules that must not drift apart:

* Every recipient is attempted independently — one failure never stops the
  rest (Pulkit, position 6 of 7, missed the report on 2026-05-22 when it did).
* A malformed address is skipped and logged as permanently undeliverable
  instead of being retried — and failing — on every 15-minute tick.
* ``on_result`` runs after EACH recipient, so a scheduled send can record who
  already has the report before the next send starts. A run that dies half way
  through then resumes with only the missing recipients instead of re-sending
  to everyone.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.gmail_sender import GMAIL_RECONNECT_REQUIRED_ERROR, send_gmail_email
from app.core.report_recipients import is_valid_report_recipient
from app.models.settings import WorkspaceSettings
from app.services.sync_settings import (
    PROGRESS_FIELD,
    claim_report_send,
    covered_recipients,
    merge_sync_settings_block,
    progress_with,
    read_sync_settings_block,
    report_slot_fields,
)

logger = logging.getLogger(__name__)

INVALID_RECIPIENT_STATUS = "invalid_recipient"

OnResult = Callable[[dict[str, Any]], Awaitable[None]]


def is_permanent_failure(result: dict[str, Any]) -> bool:
    """A failure that retrying cannot fix: the address itself is unusable.

    Gmail answers a malformed To header with HTTP 400 "Invalid To header";
    anything else (quota, 5xx, network, an expired grant) can recover.
    """
    if result.get("status") == INVALID_RECIPIENT_STATUS:
        return True
    if result.get("status") == "sent" or result.get("status_code") != 400:
        return False
    return "invalid to" in str(result.get("error") or "").lower()


def is_covered(result: dict[str, Any]) -> bool:
    """Done with this recipient for this send key: delivered, or never deliverable."""
    return result.get("status") == "sent" or is_permanent_failure(result)


async def rebuilt_email(session: AsyncSession, build: Callable[[], Awaitable[Any]], label: str) -> Any:
    """The rebuilt report's email (gtm.modules.reports.hooks) once Settings → Reports switches this
    report to it, else None. The rebuilt report only reads; if it fails, its savepoint is rolled
    back and the classic email goes out as before."""
    try:
        async with session.begin_nested():
            return await build()
    except Exception:
        logger.exception("The rebuilt %s failed; sending the classic version", label)
        return None


async def deliver_report(
    session: AsyncSession,
    *,
    recipients: list[str],
    subject: str,
    body: str,
    html_body: str | None,
    from_name: str,
    on_result: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
) -> list[dict[str, Any]]:
    """Send one report to each recipient through the connected report sender.

    Returns one result per recipient (``{"to": ..., "status": ...}``), or a
    single sender-level result without "to" when nothing could be attempted.
    """
    settings_row = await session.get(WorkspaceSettings, 1)
    if (
        not settings_row
        or not settings_row.report_sender_email
        or not settings_row.report_sender_connected_email
        or not settings_row.report_sender_token_data
    ):
        return [{"status": "not_configured", "error": "Report sender Gmail account is not connected in Settings."}]

    if settings_row.report_sender_email.lower() != settings_row.report_sender_connected_email.lower():
        return [
            {
                "status": "failed",
                "error": (
                    f"Configured report sender {settings_row.report_sender_email} does not match "
                    f"connected Gmail account {settings_row.report_sender_connected_email}."
                ),
            }
        ]

    send_results: list[dict[str, Any]] = []
    token_data = settings_row.report_sender_token_data
    reconnect_failure: dict[str, Any] | None = None
    failures: list[str] = []
    for recipient in recipients:
        if not is_valid_report_recipient(recipient):
            logger.warning("Report %r: skipping malformed recipient address %r", subject, recipient)
            result: dict[str, Any] = {
                "status": INVALID_RECIPIENT_STATUS,
                "error": "Not a valid email address; skipped. Fix it in Settings.",
            }
        elif reconnect_failure is not None:
            result = dict(reconnect_failure)
        else:
            try:
                result, token_data = await send_gmail_email(
                    token_data=token_data,
                    from_email=settings_row.report_sender_email,
                    to=recipient,
                    subject=subject,
                    body=body,
                    html_body=html_body,
                    from_name=from_name,
                )
            except Exception as exc:  # network/timeout/quota/auth — never crash the whole report
                logger.exception("Gmail send raised for %s: %s", recipient, exc)
                result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
            if result.get("reconnect_required"):
                reconnect_failure = dict(result)
        if result.get("status") != "sent" and is_permanent_failure(result):
            result = {**result, "permanent": True}
        entry = {"to": recipient, **result}
        send_results.append(entry)
        if result.get("status") != "sent":
            failures.append(f"{recipient}: {result.get('error') or 'Gmail send failed'}")
        if on_result is not None:
            await on_result(entry)

    if token_data != settings_row.report_sender_token_data:
        settings_row.report_sender_token_data = token_data
    if reconnect_failure is not None:
        settings_row.report_sender_last_error = GMAIL_RECONNECT_REQUIRED_ERROR
    elif failures:
        # Capped to fit the 500-char column; one failure per " | " segment.
        settings_row.report_sender_last_error = " | ".join(failures)[:500]
    else:
        settings_row.report_sender_last_error = None
    session.add(settings_row)
    await session.commit()
    return send_results


async def run_scheduled_send(
    session: AsyncSession,
    *,
    block_key: str,
    slot: str,
    send_key: str,
    now: datetime,
    intended_recipients: list[str],
    send: Callable[[list[str], OnResult], Awaitable[list[dict[str, Any]]]],
    extra_done_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deliver one scheduled report exactly once per ``send_key``.

    1. Skip if this key already completed; otherwise claim it atomically, so a
       second run (a backlog copy, a second beat during a rollout) skips.
    2. Send only to recipients not yet covered for THIS key, recording each one
       as soon as it is covered. Progress is kept per send key, so the daily
       and weekly passes on the weekly day can no longer clear each other's.
    3. All covered → mark the key complete. Otherwise release the claim and
       keep the progress, so the next tick retries only who is missing.

    ``send(recipients, on_result)`` builds and emails the report and returns
    its send_results. ``now`` must be timezone-aware UTC.
    """
    fields = report_slot_fields(slot)
    block = await read_sync_settings_block(session, block_key)
    if block.get(fields["done"]) == send_key:
        return {"status": "skipped", "reason": "already_sent", "send_key": send_key}
    if not await claim_report_send(session, block_key, slot=slot, send_key=send_key, now=now):
        return {"status": "skipped", "reason": "already_claimed", "send_key": send_key}

    # Re-read after the claim: progress written by an earlier, interrupted run
    # of this key is what decides who still needs the report.
    block = await read_sync_settings_block(session, block_key)
    covered = covered_recipients(block, send_key)
    retire_legacy_slot = block.get("partial_send_key") == send_key

    def _bookkeeping(progress: dict[str, list[str]]) -> dict[str, Any]:
        update: dict[str, Any] = {PROGRESS_FIELD: progress}
        if retire_legacy_slot:
            # Folded into the per-key map above; the old single slot is retired.
            update.update({"partial_send_key": None, "partial_sent_recipients": []})
        return update

    async def _record(entry: dict[str, Any]) -> None:
        recipient = str(entry.get("to") or "").strip().lower()
        if not recipient or not is_covered(entry):
            return
        covered.add(recipient)
        await merge_sync_settings_block(
            session, block_key, _bookkeeping(progress_with(block, send_key, covered))
        )
        await session.commit()

    pending = [r for r in intended_recipients if str(r).strip().lower() not in covered]
    send_results: list[dict[str, Any]] = []
    if pending:
        try:
            send_results = await send(pending, _record)
        except Exception:
            # Nothing past the recorded progress went out: hand the key back so
            # the next tick retries instead of treating it as sent.
            await merge_sync_settings_block(session, block_key, {fields["claim"]: None, fields["claim_at"]: None})
            await session.commit()
            raise

    remaining = [r for r in intended_recipients if str(r).strip().lower() not in covered]
    failed = [r.get("to") for r in send_results if r.get("to") and not is_covered(r)]
    invalid = [r.get("to") for r in send_results if r.get("to") and is_permanent_failure(r)]
    if intended_recipients and not remaining:
        await merge_sync_settings_block(
            session,
            block_key,
            {
                fields["done"]: send_key,
                "last_scheduled_send_at": now.isoformat(),
                **(extra_done_fields or {}),
                **_bookkeeping(progress_with(block, send_key, None)),
            },
        )
        status = "completed"
    else:
        await merge_sync_settings_block(session, block_key, {fields["claim"]: None, fields["claim_at"]: None})
        status = "partial_failure" if intended_recipients else "no_recipients"
        logger.warning(
            "Scheduled report %s (%s) not fully delivered: %d of %d recipients still pending (%s). "
            "Claim released; the next tick retries only those.",
            block_key, send_key, len(remaining), len(intended_recipients), failed or "no send attempted",
        )
    await session.commit()
    if invalid:
        logger.warning("Scheduled report %s (%s) skipped malformed recipient(s): %s", block_key, send_key, invalid)
    return {
        "status": status,
        "send_key": send_key,
        "recipients": list(intended_recipients),
        "send_results": send_results,
        "failed_recipients": failed,
        "skipped_invalid_recipients": invalid,
    }
