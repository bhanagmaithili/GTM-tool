"""One delivery status for every touch (spec 40.2): what became of a step, read from what the sender and Watchtower's queue recorded, and why in words for a rep."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, Text, column, table
from sqlalchemy.dialects.postgresql import UUID

# Spec 40.10's columns on a manual task. Tasks aren't mapped here.
tasks = table(
    "tasks", column("id", UUID(as_uuid=True)), column("status", String), column("source", String), column("title", Text), column("assigned_to_id", UUID(as_uuid=True)), column("entity_id", UUID(as_uuid=True)), column("enrollment_id", UUID(as_uuid=True)),
    column("step_id", UUID(as_uuid=True)), column("completed_at"), column("updated_at"), column("delivery_state", String), column("reason_code", String), column("reason_text", Text),
)  # fmt: skip

NEEDS_REVIEW, QUEUED, SENDING, SENT, DONE_BY_HAND = "needs_review", "queued", "sending", "sent", "done_by_hand"
RETRYING, NEEDS_YOU, BOUNCED, SKIPPED = "retrying", "needs_you", "bounced", "skipped"
STATES = (NEEDS_REVIEW, QUEUED, SENDING, SENT, DONE_BY_HAND, RETRYING, NEEDS_YOU, BOUNCED, SKIPPED)

# What Watchtower says when LinkedIn stops a send, in 0.3.4's words and 0.3.5's (spec 40.2): too long is checked before the limit,
# as 0.3.4's "note is N characters; LinkedIn allows 300" says neither "long" nor "limit".
_BLOCKED = (
    (("email",), "email_required", "LinkedIn wants their email address to connect. Do it by hand or skip."),
    (("characters", "too long", "long"), "note_too_long", "The note is over 300 characters. Edit it and retry."),
    (("won't allow a note", "wont allow a note", "limit"), "note_limit", "No more invitation notes this month on your LinkedIn. Send without a note, or by hand."),
)
_OTHER = {
    "profile_not_found": ("profile_not_found", "LinkedIn profile not found. Check the LinkedIn link on the prospect."),
    "skipped_by_rep": ("send_not_clicked", "Watchtower filled it in but Send wasn't clicked within 3 minutes."),
}


ALREADY_PENDING = "Already invited earlier; nothing new sent."
ALREADY_CONNECTED = "Already connected; the campaign moves to the next step."
LIMIT_USED = "Today's LinkedIn limit is used up. Goes tomorrow."
LINKEDIN_FAILED = "LinkedIn's page didn't behave as expected."
GMAIL_FAILED = "Gmail didn't accept it."
MAY_HAVE_GONE = "This may or may not have gone"
MAX_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=30)


def linkedin_reason(result: str, detail: str | None, kind: str) -> tuple[str, str]:
    """Never a raw code: what the rep reads when a LinkedIn step needs them."""
    if result == "not_connected":
        if kind == "message":
            return "not_connected", "You're not connected yet. The message waits until they accept."
        return "no_connect", "LinkedIn shows no Connect for this person (Follow only). Message them another way, or skip."
    if result == "blocked":
        said = (detail or "").lower()
        return next(((code, words) for said_as, code, words in _BLOCKED if any(word in said for word in said_as)), ("blocked", "LinkedIn stopped this one. Do it by hand or skip."))
    return _OTHER.get(result, ("failed", LINKEDIN_FAILED))


def of_draft(draft: Any, item: Any = None) -> str:
    """Where a step stands. What's over is over first. After that the latest queue item says more than the draft for anything Watchtower has touched."""
    if draft.bounced_at is not None:
        return BOUNCED
    if draft.status == "sent":
        return DONE_BY_HAND if draft.delivery_state == DONE_BY_HAND else SENT
    if item is not None and item.status in ("sent", "already_connected"):
        return SENT
    if draft.status in ("skipped", "discarded"):
        return SKIPPED
    if draft.delivery_state == NEEDS_YOU or draft.status == "failed":
        return NEEDS_YOU
    if draft.status in ("draft", "held"):
        return NEEDS_REVIEW
    if draft.claimed_at is not None or (item is not None and item.status == "picked"):
        return SENDING
    if draft.delivery_state == QUEUED:
        return QUEUED
    if draft.delivery_state == RETRYING or (item is not None and item.status == "approved" and item.attempts > 0):
        return RETRYING
    return QUEUED


def mark(draft: Any, state: str, code: str | None, words: str | None, now: datetime, *, next_at: datetime | None = None) -> None:
    draft.delivery_state, draft.reason_code, draft.reason_text, draft.next_attempt_at, draft.updated_at = state, code, words, next_at, now


def clear(draft: Any, now: datetime) -> None:
    """Nothing to say beyond what the step's own records say."""
    mark(draft, None, None, None, now)


def reopen(draft: Any, item: Any, run: Any, now: datetime, *, requeue: bool = True) -> None:
    """Back to waiting on its next go. The approval goes back on where it came off, as it's the same words. The campaign may have moved on, in which case this ends by itself when it goes (engine.advance)."""
    if requeue:
        item.status, item.picked_at, item.not_before, item.attempts, item.updated_at = "approved", None, None, 0, now
    draft.approved_by, draft.approved_at = draft.approved_by or item.approved_by, draft.approved_at or item.approved_at
    draft.status = "approved"
    reopen_run(run, now)


def reopen_run(run: Any, now: datetime) -> None:
    """A step the CRM closed before it asked the rep. Their answer is what ends it now."""
    if run is not None and run.status == "skipped":
        run.status, run.outcome, run.done_at, run.updated_at = "waiting", None, None, now
