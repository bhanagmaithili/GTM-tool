"""What Settings → My outreach inboxes and Review & send show for send-as aliases (spec 49.3 and 49.6)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class AliasOption(BaseModel):
    address: str
    display_name: str | None = None
    usable: bool
    reason: str | None = Field(None, description="Why it can't be chosen, shown in grey.")
    through: str | None = Field(None, description="The mailbox Gmail lists it under, which sends it.")


class AliasOptions(BaseModel):
    state: Literal["ready", "needs_consent", "no_mailbox", "blocked"] = Field(description="ready: pick one. needs_consent: Allow sending first. no_mailbox: reconnect the main mailbox first. blocked: see note.")
    main_email: str | None
    mailboxes: list[str] = Field(default_factory=list, description="Every mailbox of theirs whose aliases were read: the ones connected in Settings > Connections, and their outreach inboxes with a Google login of their own.")
    note: str | None = None
    options: list[AliasOption] = Field(default_factory=list)


class AliasAdd(BaseModel):
    address: str = Field(max_length=320)


class FromChoice(BaseModel):
    """One identity a card can go from, with what it has left today."""

    inbox_id: uuid.UUID
    email: str
    kind: Literal["mailbox", "alias"]
    left_today: int


class FromChange(BaseModel):
    inbox_id: uuid.UUID
