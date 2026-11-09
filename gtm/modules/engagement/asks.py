"""Does a client's email wait on an answer? A thank-you ("Looks good, thank you!") and a calendar notice ("New Time Proposed",
"Accepted: ...") are the client's touch, so the deal is alive, but nobody on our side has to answer them: they never make a
deal "waiting on us" (OneTrust and Leadoo, 9 Nov). An email with an ask, a question or an action word, or a longer message, does.

The same reading is used wherever a client "waiting on us" is told, so the Pipeline view and the deal alerts agree.
"""
from __future__ import annotations

import re

# What mail from a calendar says. The reply to these is the calendar's, not an email.
NOTICES = ("new time proposed", "invitation:", "updated invitation", "accepted:", "declined:", "tentatively accepted", "canceled event", "cancelled event", "invitation from google calendar")
SHORT = 30  # a message with no ask and no more words than this (once the quoted thread is cut) is an acknowledgement
ASK = re.compile(
    r"(\?|please (send|share|provide|sign|review|confirm|resend|forward|find|check|let)|can you|could you|would you|need (you|to|a|the)|we need|"
    r"(sign|signed|signing|nda|msa|redline|security (review|questionnaire)|invoice|w-?9|order form|sow)\b)", re.I)
_QUOTE = re.compile(r"(\bOn .{5,80} wrote:|^>|-{3,}\s*Original|\bFrom:\s)", re.I | re.M)


def is_notice(subject: str | None) -> bool:
    lowered = (subject or "").strip().lower()
    return any(lowered.startswith(prefix) or lowered.startswith("re: " + prefix) for prefix in NOTICES)


def has_ask(body: str | None) -> bool:
    return bool(ASK.search(_QUOTE.split(body or "", 1)[0]))


def is_ack(subject: str | None, body: str | None) -> bool:
    """True for a calendar notice, or for a short message with no ask. With no body to read (an old row), never: it counts as before."""
    if is_notice(subject):
        return True
    if not body:
        return False
    fresh = _QUOTE.split(body, 1)[0]
    return len(fresh.split()) <= SHORT and not ASK.search(fresh)
