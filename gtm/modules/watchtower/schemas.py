"""What the Watchtower extension, Settings and the triage lists exchange."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.modules.watchtower.vocabulary import AckStatus
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class ExtensionConfig(BaseModel):
    enabled: bool
    saves_enabled: bool
    save_cap: int
    max_alert_pages: int
    list_name: str
    min_delay_s: int
    max_delay_s: int


class QueueItem(BaseModel):
    queue_id: uuid.UUID
    name: str
    company: str
    linkedin_url: str
    salesnav_url: str | None = None


class WatchQueue(BaseModel):
    items: list[QueueItem]


class QueueAck(BaseModel):
    queue_id: uuid.UUID
    status: AckStatus
    detail: str | None = None


class IncomingSignal(BaseModel):
    """As the extension sends it. Everything's optional: one odd alert mustn't cost the rest of a sync."""

    model_config = ConfigDict(extra="ignore")

    type: str | None = None
    key: str | None = None
    person: str | None = None
    person_url: str | None = None
    company: str | None = None
    company_url: str | None = None
    post_url: str | None = None
    post_url_source: str | None = Field(None, description="Where post_url came from: 'link' (a /feed/update/ or /posts/ link on the alert) or 'id' (built from a post id). Empty when there's no post address.")
    detail: str | None = None
    time_text: str | None = None
    captured_at: str | None = None
    salesnav_type: str | None = None
    kind: str | None = None
    title: str | None = None
    headline: str | None = None


class SignalsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run_id: str | None = None
    signals: list[IncomingSignal] = Field(default_factory=list, max_length=1000)


class SignalsResult(BaseModel):
    received: int = 0
    stored: int = 0
    duplicates: int = 0
    unmatched: int = 0
    ignored: int = Field(default=0, description="At a company marked do not target, so not kept.")
    triggered: int = 0
    disabled: bool = Field(default=False, description="The extension is switched off for this person, so nothing was kept.")


class CalibrationBody(BaseModel):
    payload: Any


class SalesNavSettings(BaseModel):
    enabled: bool
    save_cap: int = Field(ge=1, le=100)
    max_alert_pages: int = Field(ge=1, le=10)
    list_name: str = Field(min_length=1, max_length=100)
    min_delay_s: int = Field(ge=5, le=600)
    max_delay_s: int = Field(ge=5, le=600)


class SalesNavPersonView(BaseModel):
    user: PersonRef
    enabled: bool = Field(description="Someone's switch. Sync also waits for their Watchtower to report a Sales Navigator page.")
    salesnav_seen_at: UtcDatetime | None = Field(None, description="When their Watchtower first reported a Sales Navigator page; empty means their sync hasn't started.")
    saves_enabled: bool
    save_cap: int | None = Field(default=None, description="Their own limit. Empty uses the org default.")
    last_sync_at: UtcDatetime | None = None
    last_client: str | None = None
    alerts_read: int = Field(default=0, description="In the last sync.")
    signals_stored: int = Field(default=0, description="In the last sync.")
    saves_today: int = 0
    errors_today: int = 0
    last_error: str | None = None
    pending: int = 0
    saved_total: int = 0
    calibration_at: UtcDatetime | None = None


class SalesNavOverview(BaseModel):
    can_edit: bool
    settings: SalesNavSettings
    people: list[SalesNavPersonView]
    last_filled_on: str | None = None
    signado_connected: bool = Field(description="Whether the server has Signado's webhook secret.")
    signado_last_at: UtcDatetime | None = Field(None, description="When Signado's last call came, signed or not.")
    signado_stored_30d: int = Field(0, description="Leads stored from Signado in the last 30 days.")
    signado_problem: str | None = Field(None, description="What went wrong with the last call, in words.")


class SalesNavPersonChange(BaseModel):
    enabled: bool | None = None
    saves_enabled: bool | None = None
    save_cap: int | None = Field(default=None, ge=1, le=100, description="Send null to go back to the org default.")


class FillResult(BaseModel):
    queued: int = 0
    retried: int = 0
    removed: int = 0


class CalibrationUpload(BaseModel):
    payload: dict[str, Any] | list[Any]


class Calibration(BaseModel):
    received_at: UtcDatetime | None = None
    payload: Any = None


OwnerState = Literal["not_in_crm", "no_owner", "no_ae", "ae_left", "has_ae", "partner_ae"]


class TriageRow(BaseModel):
    id: uuid.UUID
    source: str
    person: str | None = None
    person_url: str | None = None
    title: str | None = None
    company_name: str | None = None
    domain: str | None = None
    company_id: uuid.UUID | None = None
    type: str | None = None
    detail: str | None = None
    monitor: str | None = None
    source_url: str | None = None
    date: str | None = None
    strength: str | None = None
    created_at: UtcDatetime
    account_name: str | None = Field(None, description="The CRM account it's on: with nobody on it while waiting, or its owners once assigned.")
    ae: PersonRef | None = None
    sdr: PersonRef | None = None
    suggested_ae: PersonRef | None = Field(None, description="Waiting rows only: the account's own AE, or who'd get it from the backlog.")
    suggested_sdr: PersonRef | None = None
    owner_state: OwnerState | None = Field(
        None, description="Waiting rows: not_in_crm (no account matches), no_owner, no_ae (an SDR only), ae_left (its AE was deactivated), has_ae (the re-match will send it on), partner_ae (only Partnerships works it: the re-match sends it to its partner AE)."
    )
    sdr_left: bool = Field(False, description="The account's SDR was deactivated: the SDR slot needs someone too.")


class TriagePage(BaseModel):
    items: list[TriageRow]
    total: int
    limit: int
    offset: int
    candidates: int = 0
    unmatched: int = 0
    sent: int = Field(0, description="Signals that went to an account's AE or SDR in the last 7 days, matched or assigned.")


class AssignSignal(BaseModel):
    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None


class Nudged(BaseModel):
    told: int = Field(description="How many of the account's AE and SDR were told. 0 when they were told about it today already.")


class Attached(BaseModel):
    """A new account candidate's signals, moved onto its account."""

    account_id: uuid.UUID
    account_name: str
    moved: int
