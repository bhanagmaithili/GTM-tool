"""Does a client's email wait on an answer? A thank-you ("Looks good, thank you!") and a calendar notice ("New Time Proposed",
"Accepted: ...") are the client's touch, so the deal is alive, but nobody on our side has to answer them: they never make a
deal "waiting on us" (OneTrust and Leadoo, 9 Nov). An email with an ask, a question or an action word, or a longer message, does.

The same reading is used wherever a client "waiting on us" is told, so the Pipeline view and the deal alerts agree.
"""
from __future__ import annotations

import re

# What mail from a calendar says. The reply to these is the calendar's, not an email.
NOTICES = ("new time proposed", "invitation:", "updated invitation", "accepted:", "declined:", "tentatively accepted", "canceled event", "cancelled event", "invitation from google calendar")
SHORT = 30  # a message with no ask and no more words than this (once the quoted thread is cut) is an acknowledgement, when nobody has read it
TINY = 8  # a message this short with no ask can hold no request, whatever a read said of it
ASK = re.compile(
    r"(\?|please (send|share|provide|sign|review|confirm|resend|forward|find|check|let)|can you|could you|would you|need (you|to|a|the)|we need|"
    r"(sign|signed|signing|nda|msa|redline|security (review|questionnaire)|invoice|w-?9|order form|sow)\b)", re.I)
_QUOTE = re.compile(r"(\bOn .{5,80} wrote:|^>|-{3,}\s*Original|\bFrom:\s)", re.I | re.M)


def is_notice(subject: str | None) -> bool:
    lowered = (subject or "").strip().lower()
    return any(lowered.startswith(prefix) or lowered.startswith("re: " + prefix) for prefix in NOTICES)


def has_ask(body: str | None) -> bool:
    return bool(ASK.search(_QUOTE.split(body or "", 1)[0]))


# Where a signature starts: a closing line, "Sent from", or a dashed line.
_SIGNATURE = re.compile(r"(^\s*--\s*$|^\s*(best|best regards|kind regards|warm regards|regards|cheers|sincerely|thanks|thank you|many thanks),?\s*$|^\s*sent from my )", re.I | re.M)
_ADDRESS = re.compile(r"\S+@\S+|https?://\S+")


def fresh_text(body: str | None) -> str:
    """What the sender just wrote: no quoted thread, no signature, no addresses or links, one run of words."""
    text = _QUOTE.split(body or "", 1)[0]
    head = _SIGNATURE.split(text, 1)[0] if _SIGNATURE.search(text) and _SIGNATURE.split(text, 1)[0].strip() else text
    return " ".join(_ADDRESS.sub("", head).split())


def is_ack(subject: str | None, body: str | None, *, read: bool | None = None) -> bool:
    """True for a calendar notice, or for a message nobody has to answer. ``read`` is what the model said when it read this message
    (gtm.modules.engagement.answer): False means nothing is needed, True means an answer is; no read falls back to the plain reading,
    a short message with no ask. With no body to read either (an old row), never: it counts as before."""
    if is_notice(subject):
        return True
    fresh = fresh_text(body)
    if read is not None:
        # A read that says "needs an answer" is trusted, except for a few words with no question or ask word in them ("Looks good, thank you!").
        return not read or (bool(body) and len(fresh.split()) <= TINY and not ASK.search(fresh))
    if not body:
        return False
    return len(fresh.split()) <= SHORT and not ASK.search(fresh)
