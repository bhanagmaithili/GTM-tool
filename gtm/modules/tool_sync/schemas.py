"""What the tool connections screen shows. Names start with Tool so they stay unique in the OpenAPI document."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class ToolFieldView(BaseModel):
    name: str
    label: str
    secret: bool
    saved: bool = Field(description="A value is saved. Secret values are never returned; other values are in `value`.")
    value: str | None = None


class ToolRunView(BaseModel):
    period: date
    kind: str
    status: str
    error: str | None = None
    finished_at: datetime
    counts: dict[str, float] = Field(default_factory=dict, description="What the run read and wrote (written, skipped_manual, and the per-tool counts such as the AI answers ones).")
    notes: list[str] = Field(default_factory=list, description="What the run found in plain sentences (lead forms).")


class ToolConnectionView(BaseModel):
    tool: str
    label: str
    about: str
    cadence: str
    enabled: bool
    ready: bool = Field(description="Every field is saved, so Test connection and the switch can be used.")
    fields: list[ToolFieldView]
    csv_fallback: str
    last_synced_at: datetime | None = None
    last_period: date | None = None
    pull_since: datetime | None = Field(default=None, description="The start point of a tool that reads from now on (the lead forms): a real run only imports what was submitted after it. None until its first real run.")
    last_status: str | None = None
    last_error: str | None = None
    recent: list[ToolRunView]


class ToolConnectionList(BaseModel):
    items: list[ToolConnectionView]
    can_save_secrets: bool = Field(
        description="False when the CRM has no encryption key, so a key cannot be saved safely."
    )


class ToolValuesBody(BaseModel):
    values: dict[str, str] = Field(
        description="Field name to value. Secret fields are write-only. A blank value leaves that field as it is."
    )


class ToolSwitchBody(BaseModel):
    enabled: bool


class ToolTestResult(BaseModel):
    ok: bool
    message: str
    can_write: bool | None = Field(
        default=None,
        description="Whether the token can also do what the next step needs (post, change campaigns), from the permissions the sign-in named. None: not known or not applicable.",
    )
    write_note: str | None = Field(default=None, description="That answer in one plain sentence, shown under Test connection.")


class ToolDryRunResult(BaseModel):
    period: date
    numbers: dict[str, float]
    written: int
    skipped_manual: int
    notes: list[str] = Field(default_factory=list, description="What the run found, in plain sentences, for a tool whose result is not a number (the lead forms). Shown instead of the generic numbers line.")


class RecotapTierStatus(BaseModel):
    enabled: bool = Field(
        description="Send the ABM tier to Recotap with the daily account push. Off by default; off means the push is exactly what it was."
    )
    accounts_with_tier: int = Field(description="Accounts that have an ABM tier now (the ones that would carry it).")


class RecotapFeedStatus(BaseModel):
    enabled: bool = Field(
        description="Write Recotap's daily numbers into the metric store and its signals onto accounts (after the classic daily pull). Off by default: nothing is written."
    )
    accounts_pulled: int = Field(
        description="Recotap accounts the daily pull holds now (what the numbers would be read from)."
    )


class BrevoListRow(BaseModel):
    id: int
    name: str
    size: int = Field(description="Contacts on the list, as Brevo reports it.")


class BrevoSenderRow(BaseModel):
    id: int | None = None
    name: str
    email: str
    active: bool


class BrevoListsView(BaseModel):
    ok: bool
    message: str | None = Field(None, description="Why the lists could not be read, in words.")
    lists: list[BrevoListRow]
    senders: list[BrevoSenderRow]


class ToolConnectLink(BaseModel):
    url: str = Field(description="Where to send the browser to approve read-only access on the tool's own site.")
