"""One delivery status for every touch (spec 40.2): what became of a step, read from what the sender and Watchtower's queue recorded, and why in words for a rep."""
from __future__ import annotations

from typing import Any

NEEDS_REVIEW, QUEUED, SENDING, SENT, DONE_BY_HAND = "needs_review", "queued", "sending", "sent", "done_by_hand"
RETRYING, NEEDS_YOU, BOUNCED, SKIPPED = "retrying", "needs_you", "bounced", "skipped"
STATES = (NEEDS_REVIEW, QUEUED, SENDING, SENT, DONE_BY_HAND, RETRYING, NEEDS_YOU, BOUNCED, SKIPPED)

_BLOCKED = (
    ("email", "email_required", "LinkedIn wants their email address to connect. Do it by hand or skip."),
    ("limit", "note_limit", "No more invitation notes this month on your LinkedIn. Send without a note, or by hand."),
    ("long", "note_too_long", "The note is over 300 characters. Edit it and retry."),
)
_OTHER = {
    "profile_not_found": ("profile_not_found", "LinkedIn profile not found. Check the LinkedIn link on the prospect."),
    "skipped_by_rep": ("send_not_clicked", "Watchtower filled it in but Send wasn't clicked within 3 minutes."),
}


def linkedin_reason(result: str, detail: str | None, kind: str) -> tuple[str, str]:
    """Never a raw code: what the rep reads when a LinkedIn step needs them."""
    if result == "not_connected":
        if kind == "message":
            return "not_connected", "You're not connected yet. The message waits until they accept."
        return "no_connect", "LinkedIn shows no Connect for this person (Follow only). Message them another way, or skip."
    if result == "blocked":
        said = (detail or "").lower()
        return next(((code, words) for word, code, words in _BLOCKED if word in said), ("blocked", "LinkedIn stopped this one. Do it by hand or skip."))
    return _OTHER.get(result, ("failed", "LinkedIn's page didn't behave as expected."))


def of_draft(draft: Any, item: Any = None) -> str:
    """Where a step stands. The latest queue item says more than the draft for anything Watchtower has touched."""
    if draft.bounced_at is not None:
        return BOUNCED
    if draft.status == "sent" or (item is not None and item.status in ("sent", "already_connected")):
        return SENT
    if draft.delivery_state == NEEDS_YOU or draft.status == "failed":
        return NEEDS_YOU
    if draft.status in ("skipped", "discarded"):
        return SKIPPED
    if draft.status in ("draft", "held"):
        return NEEDS_REVIEW
    if draft.claimed_at is not None or (item is not None and item.status == "picked"):
        return SENDING
    if draft.delivery_state == RETRYING or (item is not None and item.status == "approved" and item.attempts > 0):
        return RETRYING
    return QUEUED
