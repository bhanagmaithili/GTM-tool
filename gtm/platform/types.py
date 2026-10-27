"""Shared field types for API schemas."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def _as_utc(value: datetime) -> datetime:
    # Legacy columns are naive UTC timestamps; mark them as UTC so the API
    # always sends an offset and browsers don't read them as local time.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


def utc_now_naive() -> datetime:
    """Current UTC time for writing legacy naive-timestamp columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
