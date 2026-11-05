from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

MailboxState = Literal["connected", "catching_up", "starting", "behind", "reconnect", "error", "disconnected"]
PersonState = Literal["ok", "attention", "none"]


class Mailbox(BaseModel):
    id: uuid.UUID
    address: str
    state: MailboxState = Field(
        description="connected; catching_up (history still coming in); starting (no sync yet); behind (no sync for an hour); "
        "reconnect (Google stopped accepting it); error (the last run failed); disconnected."
    )
    primary: bool = Field(description="The mailbox email from the CRM is sent from: the first one connected.")
    last_synced_at: UtcDatetime | None
    history_done: bool
    last_error: str | None
    connected_at: UtcDatetime | None


class MyMailboxes(BaseModel):
    state: PersonState = Field(description="ok; attention (a mailbox needs reconnecting or is failing); none (nothing connected). Always ok for someone whose mailbox is kept private.")
    mailboxes: list[Mailbox]
    kept_private: bool = Field(False, description="Their mailbox and calendar aren't synced, by their own choice (the not-synced list): not a fault, nothing to reconnect.")


class PersonMailboxes(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str
    state: PersonState
    mailboxes: list[Mailbox]


class TeamMailboxes(BaseModel):
    people: list[PersonMailboxes] = Field(description="Every active teammate: nothing connected first, then needing attention, then by name.")
    connected: int
    attention: int
    missing: int


class NeverLogEntry(BaseModel):
    id: uuid.UUID
    value: str = Field(description="An address (someone@firm.com) or a domain (firm.com, which covers its subdomains).")
    kind: Literal["address", "domain"]
    everyone: bool = Field(description="True: no mailbox logs it. False: only its owner's mailbox doesn't.")
    added_by: str | None
    created_at: UtcDatetime


class NeverLogList(BaseModel):
    everyone: list[NeverLogEntry]
    mine: list[NeverLogEntry]
    can_edit_everyone: bool


class NeverLogCreate(BaseModel):
    value: str = Field(min_length=3, max_length=320)
    everyone: bool = False
