"""What counts as a touch, in one place (Rakesh, 15 Nov 2026): anything a rep does to reach a person.

Sent, and the people a rep reached, count every kind of touch. Nothing here lists the kinds that count: a kind counts unless it is
written below as not a touch, so a new kind of step counts the day it is added, with no change here.

Not a touch:
- a Task step: a to-do for the rep, nothing goes to the person.
- an Instantly campaign step: a hand-off to another tool, not a touch of ours.
- what the person sent back (a reply, a message received): that is a response, counted as one.
- what the CRM writes by itself (a field change, a stage change, a note, a meeting record): these are not step kinds at all, so they never count.
A voicemail is a call's outcome, not a kind of its own: it is counted once, as the call.
"""
from __future__ import annotations

from gtm.modules.sequences.vocabulary import KINDS

NOT_A_TOUCH: dict[str, str] = {
    "task": "A to-do for the rep; nothing goes to the person.",
    "instantly": "A hand-off to another tool, not a touch of ours.",
}
# What the person did, on any channel: a response, never a touch of ours.
INBOUND_EVENTS = frozenset({"reply_received", "received"})


def is_touch(kind: str | None) -> bool:
    """A campaign step of this kind is a touch. A kind nobody has heard of yet is one."""
    return bool(kind) and kind not in NOT_A_TOUCH


def kinds() -> tuple[str, ...]:
    """Every kind of touch the CRM knows today, in the order steps are offered. It grows with the step kinds."""
    return tuple(kind for kind in KINDS if is_touch(kind))


def is_ours(event: str | None) -> bool:
    """An activity with this event is something we did, not something that came back."""
    return (event or "") not in INBOUND_EVENTS
