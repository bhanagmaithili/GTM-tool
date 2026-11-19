from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from gtm.modules.linkedin_send.loop_schemas import LoopState
from gtm.modules.linkedin_send.tags import WatchtowerTag
from gtm.modules.outreach.address_schemas import AddressHint
from gtm.modules.outreach.alias_schemas import FromChoice
from gtm.modules.outreach.count_schemas import ReviewCount  # noqa: F401  (re-exported)
from gtm.modules.outreach.hold_schemas import AccountHoldView, FitAccountView, PauseAllResult  # noqa: F401  PauseAllResult stays importable from here
from gtm.modules.outreach.meeting_note import MeetingNote
from gtm.modules.outreach.start_schemas import FinishedChoice, StartCampaign, StartResult  # noqa: F401  kept importable from here
from gtm.modules.prospect_runs.email_schemas import EmailCheck
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime
from gtm.modules.outreach.waiting_schemas import StartsLater, WaitingHeld, WaitingSummary  # noqa: F401  (re-exported)

class DraftContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_sendable: bool
    phone: str | None
    phone_status: str = Field("unknown", description="valid, invalid or unknown. A number a rep marked wrong (invalid) isn't dialled: Start calling leaves it out.")
    linkedin_url: str | None
    timezone: str | None
    buying_role: str | None
    why_this_person: str | None
    email_check: EmailCheck | None = Field(None, description="On an email step: whether their address looks wrong, and what checking it found.")
    thread_url: str | None = Field(None, description="The LinkedIn conversation with them, from the sender's Watchtower monitor: a message step's Open link lands in it.")


class DraftAccount(BaseModel):
    id: uuid.UUID
    name: str
    domain: str | None


class MessageCheck(BaseModel):
    """How the words read, from the one check on everything that goes out."""

    stops: list[str] = Field(description="What keeps it from going until it's fixed.")
    flags: list[str] = Field(description="What a person should look at. These never stop anything.")
    fixes: list[str] = Field(description="What's been tidied on a draft, or what taking fixed_text would tidy.")
    fixed_text: str | None = Field(None, description="A rep's own words with the fixes in, for them to take. Nothing changes until they do.")
    tone_read: bool = Field(False, description="Whether the AI read has run on these words, with what it found already in flags.")


class MessageToCheck(BaseModel):
    body: str = Field(max_length=50_000)
    channel: str = "email"
    prospect_id: uuid.UUID | None = None


class ToneReadResult(BaseModel):
    """The AI's read of how a message sounds. It only ever warns."""

    ran: bool = Field(description="False when the AI was off, slow, failed or over its hourly cap. The rules still ran.")
    flags: list[str] = Field(default_factory=list, description="What to change about how it sounds, in the same shape as the check's flags.")
    note: str | None = Field(None, description="Why the read didn't run.")


class SendingFrom(BaseModel):
    """Where an email goes from, as the sender will really do it."""

    kind: Literal["own", "outreach"]
    email: str | None = Field(description="The address, or None when there's nothing that can send it yet.")
    note: str | None = Field(None, description="Why there's no address.")
    signature: str | None = Field(None, description="What goes under the words from this address.")
    inbox_id: uuid.UUID | None = Field(None, description="The outreach identity it goes from, when it's one.")


class DraftCard(BaseModel):
    id: uuid.UUID
    enrollment_id: uuid.UUID
    channel: str
    channel_label: str
    step_index: int | None = Field(description="None for a signal touch, which sits outside the schedule.")
    step_total: int
    goal: str | None
    sequence_name: str
    status: str
    thread: str | None = Field(description="new or reply, for an email.")
    subject: str | None
    body: str | None
    ps_line: str | None
    edited: bool
    updated_with_signal: bool
    drafting: bool = Field(description="Studio is writing it now.")
    error: str | None
    opened: bool
    due_at: UtcDatetime | None
    approved_at: UtcDatetime | None
    scheduled_for: UtcDatetime | None
    send_after: UtcDatetime | None = None
    sent_at: UtcDatetime | None
    hold_reason: str | None
    task_id: uuid.UUID | None = Field(description="A call step's task, for the call screen to complete.")
    send_via: str | None = Field(None, description="gmail_api goes from an outreach inbox. personal is sent by hand from the rep's main mailbox.")
    inbox_email: str | None = Field(None, description="The outreach inbox it goes, or went, from.")
    capacity_wait: bool = Field(False, description="Every inbox is full today, so it waits for tomorrow unless it's sent by hand.")
    send_note: str | None = Field(None, description="Why an approved email isn't on its way yet.")
    bounced: bool = False
    watchtower: str | None = Field(None, description="Where Watchtower has got with a LinkedIn step: Waiting, Sent, Accepted or Failed.")
    watchtower_detail: str | None = Field(None, description="Why it failed.")
    watchtower_planned_at: UtcDatetime | None = Field(None, description="Waiting for Watchtower: when the rep is next due to send it on LinkedIn, inside their working hours. An estimate.")
    linkedin_state: Literal["waiting_for_linkedin", "confirmed"] | None = Field(None, description="A LinkedIn step: waiting_for_linkedin once the rep has opened it (Open link), confirmed when Watchtower saw it sent. None otherwise.")
    watchtower_tag: WatchtowerTag | None = Field(None, description="A LinkedIn step: the honest tag. confirmed (with the time), waiting, rep_word (done on the rep's word) or rep_marked. None for other channels and for a LinkedIn step not yet opened.")
    loop: LoopState | None = Field(None, description="A LinkedIn step the page told Watchtower to expect: each hop's time (CRM to Watchtower, Watchtower saw it, CRM confirmed). None when the step has no expectation.")
    linkedin_clicked_at: UtcDatetime | None = None
    linkedin_confirmed_at: UtcDatetime | None = None
    linkedin_running: bool = Field(False, description="The sender's Watchtower is 0.3.9 or later and was heard from in the last 3 days, so it confirms the step itself. False: Mark sent is the way, and it counts as sent after 48 hours.")
    delivery_state: str | None = Field(None, description="needs_review, queued, sending, sent, done_by_hand, retrying, needs_you, bounced or skipped (spec 40.2).")
    delivery_reason: str | None = Field(None, description="Why, in words for a rep.")
    reason_code: str | None = Field(None, description="What kind of reason, so a card can offer to edit the words when they're the problem.")
    next_attempt_at: UtcDatetime | None = None
    attempt: int = 0
    attempts_max: int = 3
    contact: DraftContact
    account: DraftAccount | None
    sending_from: SendingFrom | None = Field(None, description="For an email: where it goes from.")
    from_choices: list[FromChoice] = Field(default_factory=list, description="With more than one identity and no earlier thread: the From drop-down, chosen one included (spec 49.6).")
    message_check: MessageCheck | None = Field(None, description="How the words read, while they can still change.")
    address_hint: AddressHint | None = Field(None, description="A LinkedIn step with no address: the suggestion kept for them (Accept or Reject), or that the rep said they can't be found. None when there's nothing kept.")
    meeting_note: MeetingNote | None = Field(None, description="Someone else at the account has a meeting booked, or just missed one: a note only, nothing pauses.")


class SendBackResult(BaseModel):
    returned: int = Field(description="LinkedIn steps put back on Review & send as drafts, words kept.")
    skipped: int = Field(0, description="Left alone: Watchtower had them in hand right now, or they're held for Not a fit.")


class DraftDetail(BaseModel):
    """What went into a draft, for whoever's reading it."""

    card: DraftCard
    signals: list[dict[str, Any]]
    touches: list[dict[str, Any]]
    inputs: dict[str, Any] | None


class TemplateOption(BaseModel):
    id: uuid.UUID
    name: str


class StageOption(BaseModel):
    id: str
    label: str


class StartContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    buying_role: str | None
    ticked: bool = Field(description="An economic buyer or champion who can join.")
    ok: bool
    reason: str | None = Field(description="Why they can't join.")
    note: str | None


class CampaignStart(BaseModel):
    task_id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    contacts: list[StartContact]
    template: TemplateOption | None
    templates: list[TemplateOption]


class FinishedCampaign(BaseModel):
    task_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    company_name: str | None


PauseReason = Literal[
    "replied_handling_personally", "replied_not_now", "replied_not_interested", "meeting_booked", "in_active_conversation_elsewhere", "wrong_person", "referred_to_someone_else", "contact_left_company", "account_on_hold", "do_not_contact", "other",
]  # fmt: skip


class PauseBody(BaseModel):
    reason: PauseReason
    comment: str = Field(min_length=15, max_length=2000, description="What exactly happened. It goes on the timeline and to the agents.")
    resume_on: date | None = None

    @field_validator("comment")
    @classmethod
    def _real_comment(cls, value: str) -> str:
        if len(value.strip()) < 15:
            raise ValueError("Say what happened, in at least 15 characters.")
        return value


class ResumeBody(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("comment")
    @classmethod
    def _real_comment(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Say why it's starting again.")
        return value


class KeepPausedBody(BaseModel):
    resume_on: date | None = None


class PauseView(BaseModel):
    id: uuid.UUID
    enrollment_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    company_id: uuid.UUID | None
    company_name: str | None
    rep_name: str | None
    reason: str
    reason_label: str
    comment: str
    resume_on: date | None
    created_at: UtcDatetime
    resumed_at: UtcDatetime | None
    resume_comment: str | None
    review_status: str | None = Field(None, description="pending, approved, sent_back or withdrawn: Annie's review of a rep's pause.")
    review_note: str | None = None
    scope: str = Field("person", description="account when it came from Pause account (one decision for the whole account), person for one campaign.")


class ReplyDecision(BaseModel):
    """Someone replied, and the rep decides what happens to their campaign (spec 24.2)."""

    task_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    company_name: str | None
    category: str | None = Field(None, description="What the reply agent says it is. Empty when it couldn't read it.")
    category_label: str | None = None
    summary: str | None = None
    reason: str | None = Field(None, description="Why the agent suggests what it does.")
    excerpt: str | None = Field(None, description="The start of what they wrote.")
    suggested_action: str
    return_date: date | None = None
    referral_name: str | None = None
    opted_out: bool = Field(description="Already handled: they're do not contact, and the rep can only look.")
    campaign_waiting: bool = Field(description="Their campaign is paused until this is decided.")
    held: int = Field(description="Drafts held until this is decided.")
    received_at: UtcDatetime | None = None


class DraftNow(BaseModel):
    email: str = Field(min_length=3, max_length=320, description="The contact's email address.")


class ReplyChoice(BaseModel):
    choice: Literal["pause", "continue", "reschedule", "meeting_booked", "referral", "replace", "acknowledge"]
    on: date | None = Field(None, description="When Reschedule brings the campaign back.")


class ReviewPage(BaseModel):
    rep: PersonRef
    can_choose_rep: bool
    paused: list[PauseView]
    holds: list[AccountHoldView] = Field(default_factory=list, description="Accounts the rep holds because no campaign was running there: nothing new starts for them until the resume date or they resume.")
    fit_accounts: list[FitAccountView] = Field(default_factory=list, description="Accounts that are Not a fit while a campaign of the rep's is still running: one card each, until they pause or hold it.")
    reply_decisions: list[ReplyDecision]
    starts: list[CampaignStart]
    starts_waiting: int = Field(0, description="Accounts just assigned whose start card is hidden because nobody there is ready yet: prospecting may still be finding them.")
    finished: list[FinishedCampaign]
    replies: list[DraftCard]
    due_today: list[DraftCard]
    overdue: list[DraftCard]
    approved: list[DraftCard]
    upcoming: list[DraftCard]
    sent_today: list[DraftCard]
    needs_you: list[DraftCard] = Field(default_factory=list, description="Approved steps that can't go without the rep: Retry, Do it by hand or Skip.")
    waiting_for_watchtower: list[DraftCard] = Field(default_factory=list, description="Approved LinkedIn steps the rep has not sent yet, or Watchtower has not confirmed.")
    watchtower_on: bool = Field(False, description="Watchtower is on for this rep: it reads their LinkedIn to confirm what they send. It sends nothing.")
    watchtower_sends: bool = Field(False, description="Only a Watchtower of 0.3.8 or older sends this rep's LinkedIn steps. False with watchtower_on true: it only reads, so the rep sends by hand.")
    verify_mark_sent: bool = Field(False, description="Mark sent on LinkedIn waits for Watchtower to find it (the LinkedIn sending switch).")
    waiting_for_room: int = Field(description="People waiting only for room in this rep's day. Anyone held for another reason is in waiting_held, with it.")
    waiting_summary: WaitingSummary | None = Field(None, description="What the room comes to and about how long the line takes to clear.")
    waiting_held: list[WaitingHeld] = Field(default_factory=list, description="Campaigns that haven't started for a reason other than room or a start date, each with it. The rep ends them or keeps waiting; nothing ends one for them.")
    starting_later: list[StartsLater] = Field(default_factory=list, description="People only scheduled to start later (a start date, nothing else holding them), each with why. Shown in Upcoming, not a to-do.")
    inbox_note: str | None = Field(None, description="Why this rep's campaign email can't go, when none of their inboxes can send.")


class InboxView(BaseModel):
    """Never its tokens."""

    id: uuid.UUID
    email: str
    owner: PersonRef
    status: str = Field(description="warming, active, paused or disconnected.")
    warmup_started_at: UtcDatetime
    can_send_from: UtcDatetime
    warmup_waived: bool
    daily_cap: int | None = Field(description="Empty: the cap in Settings → Outreach.")
    cap_today: int = Field(description="What it can send today, after the warm-up gate and the ramp.")
    sent_today: int
    sent_today_manual: int
    sent_7d: int
    bounces_7d: int
    paused_reason: str | None
    last_error: str | None
    signature: str | None
    last_synced_at: UtcDatetime | None
    can_change: bool
    kind: Literal["mailbox", "alias"] = Field("mailbox", description="Its own Google login, or a send-as alias of the owner's main mailbox (spec 49).")
    sends_through: str | None = Field(None, description="For an alias: the main mailbox that sends it.")


class InboxesOverview(BaseModel):
    connect_blocked: str | None = Field(description="Why this person can't connect one now.")
    default_cap: int = Field(description="The cap in Settings → Outreach, for an inbox without its own.")
    domains: list[str]
    warmed_domains: list[str] = Field(default_factory=list, description="Already warmed (49.8): a new inbox on one sends from day one.")
    is_admin: bool
    inboxes: list[InboxView]


class InboxSignature(BaseModel):
    signature: str = Field(max_length=4000, description="Kept as a message's words are: line breaks, **bold**, [words](url). Empty for none.")


class TestMailSent(BaseModel):
    to: str = Field(description="Their own address, the only place a test goes.")
    sent_from: str


class InboxChange(BaseModel):
    warmup_started_on: date | None = None
    daily_cap: int | None = Field(None, ge=1, le=200)


class ConnectLink(BaseModel):
    url: str


class ManualSend(BaseModel):
    url: str = Field(description="Opens Gmail's compose window with this email filled in.")
    inbox_email: str | None = Field(description="Which inbox, or None for the rep's main mailbox.")


class DraftEdit(BaseModel):
    subject: str | None = Field(None, max_length=500)
    body: str = Field(max_length=20000)


class RegenerateDraft(BaseModel):
    instruction: str | None = Field(None, max_length=1000)


class BulkApprove(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class BulkSkipped(BaseModel):
    id: uuid.UUID
    reason: str


class BulkResult(BaseModel):
    approved: int
    skipped: list[BulkSkipped]


class OutreachSettings(BaseModel):
    domains: list[str] = Field(default_factory=list, max_length=50)
    warmed_domains: list[str] = Field(default_factory=lambda: ["beaconli.com", "beaconli.co"], max_length=50, description="Already warmed (spec 49.8): a new outreach inbox on one of these starts active, with warm-up waived and the normal cap and ramp.")
    default_sequence_id: uuid.UUID | None = None
    ps_line: str = Field(max_length=500)
    window_start: str
    window_end: str
    inbox_cap: int = Field(ge=1, le=200)
    ramp_week_1: int = Field(ge=1, le=200)
    ramp_week_2: int = Field(ge=1, le=200)
    bounce_pause_rate: float = Field(gt=0, le=1)
    bounce_min_sends: int = Field(50, ge=10, le=200, description="Sends in the last 7 days before the bounce rate can pause an inbox. Fewer than this and it is never paused for bounces.")
    new_per_day: int | None = Field(None, ge=0, le=500, description="The most new people a rep starts in a day. Empty: whatever their inboxes can carry.")
    send_now_outside_hours: bool = Field(True, description="Reps can send now outside the person's hours (spec 43.3).")
    late_stages: list[str] = Field(default_factory=list, description="Someone whose account has an open deal in one of these can't join a campaign.")
    alias_mailbox_cap: int = Field(40, ge=1, le=500, description="The most outreach a main mailbox sends in a day across all its aliases (spec 49.4). Mail the rep writes never counts.")
    aliases_in_partnerships: bool = Field(False, description="Partnerships can use send-as aliases too. Off until Rakesh says.")


class OutreachSettingsView(OutreachSettings):
    can_edit: bool
    templates: list[TemplateOption]
    stages: list[StageOption]
