"""What the "What went out today" card and Day review read (spec 40.11)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.linkedin_send.loop_schemas import LoopState
from gtm.modules.linkedin_send.tags import WatchtowerTag
from gtm.modules.outreach.hold_schemas import FitAccountView
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class DeliveryItem(BaseModel):
    kind: Literal["step", "task"] = Field(description="A campaign step's words, or a manual task beside the campaign.")
    id: uuid.UUID
    contact_id: uuid.UUID
    enrollment_id: uuid.UUID | None = Field(None, description="Its campaign, for Pause.")
    account_id: uuid.UUID | None = None
    name: str
    account: str | None
    channel: str
    channel_label: str
    state: str = Field(description="needs_review, queued, sending, sent, done_by_hand, retrying, needs_you, bounced or skipped.")
    reason: str | None = Field(description="Why, in words for a rep. Never a raw code.")
    reason_code: str | None = None
    at: UtcDatetime | None = Field(description="When it went, or when it's due to.")
    next_attempt_at: UtcDatetime | None = None
    attempt: int = 0
    attempts_max: int = 3
    inbox_email: str | None = None
    subject: str | None = None
    body: str | None = None
    email: str | None = None
    linkedin_url: str | None = None
    timezone: str | None = None
    linkedin_state: Literal["waiting_for_linkedin", "confirmed"] | None = Field(None, description="A LinkedIn step: waiting_for_linkedin once the rep has opened it, confirmed when Watchtower saw it sent.")
    watchtower_tag: WatchtowerTag | None = Field(None, description="A LinkedIn step: the honest tag. confirmed (with the time), waiting, rep_word (done on the rep's word) or rep_marked. None for other channels and for a LinkedIn step not yet opened.")
    loop: LoopState | None = Field(None, description="A LinkedIn step the page told Watchtower to expect: each hop's time (CRM to Watchtower, Watchtower saw it, CRM confirmed). None when the step has no expectation.")
    linkedin_clicked_at: UtcDatetime | None = None
    linkedin_confirmed_at: UtcDatetime | None = None
    linkedin_running: bool = Field(False, description="The rep's Watchtower is 0.3.9 or later and heard from in the last 3 days, so it confirms the step itself.")
    linkedin_thread_url: str | None = Field(None, description="A message step: the LinkedIn conversation with them, from the rep's Watchtower monitor.")
    from_go_live: bool = Field(False, description="Part of the one-time group of what go-live day left for this rep.")
    earlier: bool = Field(False, description="It's been waiting on them since before today.")


class DeliveryCounts(BaseModel):
    sent: int
    queued: int
    retrying: int
    needs_you: int


class EmailLine(BaseModel):
    email: str
    sent: int
    cap: int
    next_at: UtcDatetime | None


class Deliveries(BaseModel):
    rep: PersonRef
    can_choose_rep: bool
    counts: DeliveryCounts
    fit_accounts: list[FitAccountView] = Field(default_factory=list, description="Not a fit accounts with a campaign still running, one each: the rep decides once for the account.")
    items: list[DeliveryItem]
    email_lines: list[EmailLine]
    no_inbox: bool = Field(description="None of this rep's outreach inboxes can send today.")


class StepRetry(BaseModel):
    text: str | None = Field(None, max_length=8000, description="The words to send instead, when the problem was the words. Pressing Retry approves them.")


class StepSendNow(BaseModel):
    approve: bool = Field(False, description="Approve it as it stands first: Approve and send now.")
    after_hours_ok: bool = Field(False, description="The rep saw it's after hours where the person is, and said send anyway.")


class StepsSendNow(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=20, description="At most 20 at a time, and still a minute apart.")
    after_hours_ok: bool = False


class SendNowSkipped(BaseModel):
    id: uuid.UUID
    reason: str


class SendNowResult(BaseModel):
    going: list[uuid.UUID]
    skipped: list[SendNowSkipped]


class StepDoneByHand(BaseModel):
    note: str | None = Field(None, max_length=2000)


class StepAttempt(BaseModel):
    attempt_no: int
    started_at: UtcDatetime
    finished_at: UtcDatetime | None
    result: str = Field(description="In words for a rep.")
    reason: str | None
    client: str | None
    inbox_email: str | None


class StepDelivery(BaseModel):
    id: uuid.UUID
    channel: str
    channel_label: str
    step_index: int | None
    state: str
    reason: str | None
    reason_code: str | None = None
    at: UtcDatetime | None
    next_attempt_at: UtcDatetime | None = None
    linkedin_state: Literal["waiting_for_linkedin", "confirmed"] | None = Field(None, description="A LinkedIn step: waiting_for_linkedin once the rep has opened it, confirmed when Watchtower saw it sent.")
    watchtower_tag: WatchtowerTag | None = Field(None, description="A LinkedIn step: the honest tag. confirmed (with the time), waiting, rep_word (done on the rep's word) or rep_marked. None for other channels and for a LinkedIn step not yet opened.")
    loop: LoopState | None = Field(None, description="A LinkedIn step the page told Watchtower to expect: each hop's time (CRM to Watchtower, Watchtower saw it, CRM confirmed). None when the step has no expectation.")
    linkedin_clicked_at: UtcDatetime | None = None
    linkedin_confirmed_at: UtcDatetime | None = None
    linkedin_running: bool = Field(False, description="The sender's Watchtower is 0.3.9 or later and heard from in the last 3 days, so it confirms the step itself.")
    attempts: list[StepAttempt]


class ContactDeliveries(BaseModel):
    steps: list[StepDelivery]
