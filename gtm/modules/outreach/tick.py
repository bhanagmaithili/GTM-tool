"""Campaigns' share of the minute: people waiting for room, new signals, and anything that needs writing."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import expiry_reminder
from gtm.modules.faq import suggest as faq_suggest
from gtm.modules.linkedin_send import held_text, intake_archive, not_accepted
from gtm.modules.linkedin_send import loop as linkedin_loop
from gtm.modules.linkedin_send import queue as linkedin_queue
from gtm.modules.linkedin_send import seen as linkedin_seen
from gtm.modules.linkedin_send import verify as linkedin_verify
from gtm.modules.marketing_plan import review_reminder
from gtm.modules.rep_tags import sweep as rep_tags_sweep
from gtm.modules.outreach import campaign, drafter, overdue_reminder, partner_starts, pieces, rep_learning, reply_tone, scheduled_held, signals


async def run(session: AsyncSession, now: datetime, *, allowed: bool) -> dict[str, int]:
    released = await campaign.release_queued(session, now)
    await campaign.close_done(session, now)
    handled = await signals.scan(session, now) if allowed else 0
    planned = await drafter.plan(session, now, allowed=allowed)
    planned += await pieces.plan(session, now, allowed=allowed)
    returned = await linkedin_queue.sweep(session, now)
    returned += await linkedin_seen.sweep(session, now)
    returned += await linkedin_verify.reconcile(session, now)
    returned += await linkedin_verify.expire(session, now)
    held = await scheduled_held.sweep(session, now)
    # Last, and each handles its own errors, so nothing above can be held up by it.
    reminded = await overdue_reminder.sweep(session, now)
    partner_started = await partner_starts.sweep(session, now)
    await review_reminder.sweep(session, now)  # A6-3: the monthly review-site numbers task (one per month, its own row only)
    await expiry_reminder.sweep(session, now)  # D38-2: a task 30 days before an approved fact ends (OFF unless the Marketing settings blob says so)
    expectations = await linkedin_loop.sweep(session, now)
    not_accepted_ended = await not_accepted.expire_waiting(session, now)
    intake_archived = await intake_archive.archive_old(session, now)
    held_expired = await held_text.sweep(session, now)
    learned = await rep_learning.derive_all(session, now)
    tags_removed = await rep_tags_sweep.run(session, now)
    suggested = await faq_suggest.run(session, now)
    toned = await reply_tone.run(session, now)
    return {"scheduled_held": held, "campaigns_released": released, "signals_handled": handled, "draft_runs_planned": planned, "linkedin_returned": returned, "rep_rules_proposed": learned, "faq_suggestions": suggested, "reply_tones_read": toned, "overdue_reminders_changed": reminded, "partner_starts_added": partner_started, "linkedin_not_accepted": not_accepted_ended, "linkedin_expectations_changed": expectations, "linkedin_intake_archived": intake_archived, "linkedin_held_expired": held_expired, "rep_tags_removed": tags_removed}
