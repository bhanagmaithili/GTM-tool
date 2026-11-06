"""Send later (Rakesh, 6 Nov 2026): approving an email for a date and time the rep picks, in their own timezone. It's still an approval, and nothing about the
checks changes: a Not a fit, a finance title, a do not contact and the rest are all asked again when it's due, as for any send. Unapprove cancels it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field

from gtm.platform.errors import Unprocessable

MIN_AHEAD = timedelta(minutes=5)
MAX_AHEAD = timedelta(days=90)


class ApproveLater(BaseModel):
    send_after: datetime = Field(description="Send no earlier than this: an instant, which the app builds from the time the rep picked in their own timezone.")


def when(send_after: datetime | None, now: datetime) -> datetime | None:
    """The time as the naive UTC the database keeps, or why it can't be one."""
    if send_after is None:
        return None
    at = send_after.astimezone(timezone.utc).replace(tzinfo=None) if send_after.tzinfo else send_after
    if at < now + MIN_AHEAD:
        raise Unprocessable("Pick a time at least 5 minutes from now, or approve it to send as soon as it can.")
    if at > now + MAX_AHEAD:
        raise Unprocessable("Pick a time within the next 90 days.")
    return at
