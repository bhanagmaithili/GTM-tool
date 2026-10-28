"""Follow-up due reminders for prospects (the SDR equivalent of deal_reminders).

Finds prospects whose `next_followup_at` has passed and fires a one-time in-app
(+ push) notification to the owning SDR/rep. Reps were setting follow-up dates
(or having them auto-set on a callback disposition) but nothing nudged them when
the callback came due — the reminder loop was dark on the prospect side.

Idempotent: the notification dedup_key includes the due timestamp, so a given
due date notifies exactly once; rescheduling produces a fresh reminder.

Setting a follow-up ("Set a follow-up" on Prospects, or a logged call's
follow-up) files the date on the prospect, which My day and this job read, and
the note typed with it on a reminders row due at the same time. Nothing else
shows that note, so the reminder says it.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from app.repositories.visibility import unscoped_for_background_job
from app.database import task_session
from app.models.contact import Contact
from app.models.reminder import Reminder
from app.services.notifications import create_notification

logger = logging.getLogger(__name__)

# Bound the scan to recently-due follow-ups (don't re-nudge ancient overdue ones).
LOOKBACK_DAYS = 14
# No point nudging a follow-up on a prospect that's already terminal/booked.
_TERMINAL_STATUSES = {"not_interested", "meeting_booked", "bounced", "unsubscribed", "do_not_contact"}
# A note belongs to the follow-up it was set with: its reminder is due at the same moment.
SAME_TIME = timedelta(minutes=1)


def notes_set_with(follow_ups: dict[UUID, datetime], reminders: list[tuple[UUID, str, datetime]]) -> dict[UUID, str]:
    """Each prospect's note from the newest pending reminder due at its follow-up (``reminders`` newest first)."""
    notes: dict[UUID, str] = {}
    for contact_id, note, due_at in reminders:
        due = follow_ups.get(contact_id)
        if contact_id not in notes and due and (note or "").strip() and abs(due_at - due) <= SAME_TIME:
            notes[contact_id] = note.strip()
    return notes


def reminder_body(note: str | None, call_notes: str | None) -> str:
    """The note set with the follow-up, then the last call's notes when they add something; else just those notes."""
    last = (call_notes or "").strip()
    if note:
        return f"{note} · Last call: {last}" if last and last not in note else note
    return last or "Time to follow up with this prospect."


async def send_due_prospect_followup_reminders() -> dict[str, int]:
    # Loop-safe across Celery's per-task event loops (see deal_reminders).
    async with task_session() as session:
        now = datetime.utcnow()
        window_start = now - timedelta(days=LOOKBACK_DAYS)

        from app.repositories.contact import active_account_contact_filter

        rows = (
            await session.execute(
                unscoped_for_background_job(Contact, "prospect reminders system work").where(
                    Contact.next_followup_at.is_not(None),
                    Contact.next_followup_at <= now,
                    Contact.next_followup_at >= window_start,
                    # No nudges for prospects of disabled (not_a_fit/dnd)
                    # accounts — they are out of the queue; their follow-up
                    # dates are kept and become actionable again on re-enable.
                    active_account_contact_filter(),
                )
            )
        ).scalars().all()
        pending = (await session.execute(
            select(Reminder.contact_id, Reminder.note, Reminder.due_at)
            .where(Reminder.contact_id.in_([c.id for c in rows]), Reminder.status == "pending")
            .order_by(Reminder.created_at.desc())
        )).all() if rows else []
        notes = notes_set_with({c.id: c.next_followup_at for c in rows}, [tuple(r) for r in pending])

        checked = 0
        notified = 0
        for contact in rows:
            owner = contact.sdr_id or contact.assigned_to_id
            if not owner:
                continue
            if (contact.sequence_status or "").strip().lower() in _TERMINAL_STATUSES:
                continue
            checked += 1
            due_iso = contact.next_followup_at.isoformat()
            name = f"{contact.first_name or ''} {contact.last_name or ''}".strip() or contact.email or "prospect"
            note = await create_notification(
                session,
                user_id=owner,
                type="prospect_followup_due",
                title=f"Follow-up due — {name}",
                body=reminder_body(notes.get(contact.id), contact.call_notes),
                action_payload={"contact_id": str(contact.id), "url": f"/prospects/{contact.id}"},
                dedup_key=f"prospect_followup_due:{contact.id}:{due_iso}",
                push=True,
            )
            if note.created_at and note.created_at >= now - timedelta(minutes=5):
                notified += 1

        logger.info("prospect follow-up reminders: checked=%s notified=%s", checked, notified)
        return {"checked": checked, "notified": notified}
