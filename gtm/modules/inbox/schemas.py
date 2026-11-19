"""Inbox items as the inbox shows them: what it's about, where it leads, and what's been done with it."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

InboxBox = Literal["action", "updates", "done"]


class InboxRecord(BaseModel):
    """The deal, prospect, account or meeting an item is about."""

    type: Literal["deal", "prospect", "account", "meeting"]
    id: uuid.UUID
    name: str | None


class InboxItem(BaseModel):
    id: uuid.UUID
    kind: str
    kind_label: str
    box: Literal["action", "updates"]
    priority: Literal["urgent", "normal", "fyi"]
    title: str
    body: str | None
    link: str | None = Field(description="Where opening it goes (its record, or the page its producer names); none only when there is nothing to open.")
    record: InboxRecord | None
    created_at: UtcDatetime
    read: bool
    done_at: UtcDatetime | None
    snoozed_until: UtcDatetime | None
    can_accept: bool = Field(description="It offers a one-click action (create the suggested deal).")


class InboxCounts(BaseModel):
    action: int = Field(description="Things to do, not done and not snoozed.")
    updates: int = Field(description="Unread news.")
    snoozed: int
    expired: int = Field(0, description="Things to do nobody acted on in two weeks: they've left Needs action.")
    other_workspace: int = Field(0, description="Open alerts waiting in the other workspace (Sales or Partnerships), which this view doesn't list.")


class InboxPage(BaseModel):
    items: list[InboxItem]
    counts: InboxCounts


class Snooze(BaseModel):
    until: UtcDatetime = Field(description="When it comes back, unread.")
