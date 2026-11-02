"""Where a deal came from, worked out when it's created. A rep only ever says Referral or Partner: the CRM knows the rest."""
from __future__ import annotations

from gtm.modules.deals.filters import marketing_parts

CHOSEN_BY_A_REP = ("referral", "partner")
_BOOKED_FROM = {"call": "cold_call", "linkedin": "linkedin"}


def source_of(*, chosen: str | None = None, marketing: bool = False, channel: str | None = None, booked_from: str | None = None) -> str:
    """Marketing leads came in or came from an event. Anything else came from outreach, by whichever channel booked it."""
    if chosen in CHOSEN_BY_A_REP:
        return chosen
    if marketing:
        return "event" if marketing_parts(channel)[0] == "events" else "inbound"
    return _BOOKED_FROM.get((booked_from or "").strip().lower(), "outbound")
