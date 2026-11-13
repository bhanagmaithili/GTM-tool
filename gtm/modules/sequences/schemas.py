"""Sequences as the builder, the sequence page, a prospect's Outreach tab and Settings → Sequences see them."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Kind = Literal["email", "call", "linkedin", "whatsapp", "task", "instantly"]
WaitUnit = Literal["business_days", "days", "hours"]
Condition = Literal["has_phone", "has_linkedin", "linkedin_connected", "no_linkedin_connection"]


class Variant(BaseModel):
    subject: str | None = Field(None, max_length=300)
    body: str | None = Field(None, max_length=20000)


class StepIn(BaseModel):
    """One step as the builder saves it; steps are saved whole, in order."""

    kind: Kind
    wait_amount: int = Field(0, ge=0, le=365)
    wait_unit: WaitUnit = "business_days"
    email_mode: Literal["auto", "review"] | None = None
    subject: str | None = Field(None, max_length=300)
    body: str | None = Field(None, max_length=20000)
    thread_reply: bool = True
    ai_instructions: str | None = Field(None, max_length=4000)
    title: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=4000)
    condition: Condition | None = None
    variant_b: Variant | None = None
    instantly_campaign_id: str | None = Field(None, max_length=100)
    ai_draft: bool = Field(True, description="Studio writes it for each person. Off, the step's own words go to the rep to check.")
    goal: str | None = Field(None, max_length=1000, description="What this step should do, for whoever writes it.")
    send_via: Literal["gmail_api", "personal", "instantly"] | None = None
    linkedin_category: Literal["connection", "dm", "inmail", "follow_up"] | None = None


class Step(StepIn):
    id: uuid.UUID
    number: int
    summary: str = Field(description='In plain words, e.g. "Wait 2 business days, then email (sent automatically)".')
    problems: list[str] = Field(description="What stops this version going live, e.g. a first email with no subject.")


class SequenceSettings(BaseModel):
    """A sequence's own rules; empty ones use the workspace's (Settings → Sequences)."""

    window_start: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    window_end: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    days: list[int] | None = None
    reply_scope: Literal["person", "company"] | None = None
    stop_on_meeting: bool = True
    stop_on_deal: bool = True
    general_prompt: str | None = Field(None, max_length=4000, description="Anything this campaign's drafts should do beyond Settings → Prompts.")


class PeopleCounts(BaseModel):
    queued: int = 0
    active: int = 0
    paused: int = 0
    completed: int = 0
    stopped: int = 0
    removed: int = 0


class SequenceSummary(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    status_label: str
    shared: bool
    reviewed: bool = Field(default=False, description="Nothing goes without a rep's click.")
    closed_to_new: bool = Field(default=False, description="It sends on its own, so the people in it finish and nobody new joins.")
    owner: PersonRef | None
    mine: bool
    kinds: list[str] = Field(description="The live version's step kinds, in order.")
    step_count: int
    version: int | None
    has_draft: bool
    people: PeopleCounts
    replied: int
    meetings: int
    updated_at: UtcDatetime


class VersionRef(BaseModel):
    id: uuid.UUID
    number: int
    status: str
    published_at: UtcDatetime | None
    by: PersonRef | None
    note: str | None
    people: int


class SequenceDetail(SequenceSummary):
    steps: list[Step] = Field(description="The live version, or the draft when nothing is live yet.")
    draft_steps: list[Step] | None = Field(description="The draft being edited, when there is one.")
    settings: SequenceSettings
    versions: list[VersionRef]
    can_edit: bool


class Template(BaseModel):
    key: str
    name: str
    summary: str
    kinds: list[str]


class SequenceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    template: str = "blank"
    description: str | None = Field(None, max_length=1000)
    shared: bool = True


class SequencePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=1000)
    shared: bool | None = None
    settings: SequenceSettings | None = None


class DraftSave(BaseModel):
    steps: list[StepIn] = Field(max_length=30)


class Publish(BaseModel):
    note: str | None = Field(None, max_length=300)


class EnrollCheckIn(BaseModel):
    prospect_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    send_as: Literal["me", "owner"] | None = Field(
        None, description="Send from my mailbox, or from each prospect's own SDR or AE. Unset: mine, or their SDR or AE when an admin adds people they don't own."
    )
    everyone: bool = Field(False, description="Everyone at an account at once: people on its open deals stay out, so a campaign never cuts across a live conversation.")


class LeftOutIn(BaseModel):
    prospect_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class LeftOut(BaseModel):
    """Someone nobody can add to any sequence, shown before a sequence is picked."""

    prospect_id: uuid.UUID
    name: str
    reason: str


class EnrollCheck(BaseModel):
    prospect_id: uuid.UUID
    name: str
    ok: bool
    reason: str | None
    note: str | None = None
    blockers: list[str] = Field(default_factory=list, description="Every judgement call holding them back, the first being the one in reason: cooldown, replied_well, set_aside, on_deal, customer, below_director, ceo, late_deal, open_deal or teammate. Empty for what nobody can override.")
    also: list[str] = Field(default_factory=list, description="The reasons after the first, which an override lets them past too.")
    can_override: bool = Field(False, description="You may let them past it: an admin, or an AE on them or their account.")
    overridden: str | None = Field(None, description="What they were let past.")


class EnrollOverride(BaseModel):
    prospect_id: uuid.UUID
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)] = Field(description="Why they should join anyway. It goes on their timeline and in the access log.")


class EnrollIn(EnrollCheckIn):
    overrides: list[EnrollOverride] = Field(default_factory=list, max_length=500, description="People to add past a blocker. Only lets them join: every email still waits for a rep.")
    start_at: datetime | None = None
    stagger_days: int = Field(0, ge=0, le=10, description="Start each next person this many business days after the one before.")
    as_account: bool = Field(False, description="Enrolled together: a reply from one pauses the others.")


class EnrollResult(BaseModel):
    enrolled: int
    queued: int = Field(default=0, description="Waiting for room in the rep's day, and started by themselves as it opens.")
    skipped: list[EnrollCheck]


class RunView(BaseModel):
    id: uuid.UUID | None = Field(description="None for a step not reached yet.")
    number: int
    kind: str
    kind_label: str
    status: str
    status_label: str
    summary: str
    due_at: UtcDatetime | None
    done_at: UtcDatetime | None
    subject: str | None
    body: str | None
    attention: str | None
    outcome: str | None
    task_id: uuid.UUID | None
    can_edit: bool = Field(description="An email not sent yet: its words can change for this person.")
    can_send: bool = Field(description="An email waiting for review, or one needing a fix that's now ready.")
    can_draft: bool = Field(description="A step Zippy writes, not drafted yet.")
    held: str | None = Field(None, description="Why this open step won't be sent (Not a fit, a rejected person, a finance title, a deleted account). It can't be skipped: the rep pauses or ends the campaign.")


class EnrollmentView(BaseModel):
    id: uuid.UUID
    sequence_id: uuid.UUID
    sequence_name: str
    version: int | None
    status: str
    status_label: str
    stop_reason: str | None
    stop_label: str | None
    paused_until: UtcDatetime | None
    pause_reason: str | None
    # A reviewed campaign is paused and resumed with a reason (spec 30), through this.
    reviewed: bool = False
    campaign_pause_id: uuid.UUID | None = None
    sender: PersonRef | None
    sender_email: str | None = Field(None, description="The sender's own mailbox, which this sequence's email goes from.")
    sender_signature: str | None = Field(None, description="What goes under the words from that mailbox.")
    enrolled_at: UtcDatetime
    replied_at: UtcDatetime | None
    reply_tone: str | None
    runs: list[RunView]


class LegacyDraft(BaseModel):
    subject: str | None
    body: str


class Engagement(BaseModel):
    """Every touch so far, by anyone; emails a sequence sent count, and are also shown on their own."""

    emails_sent: int
    automatic_emails: int = Field(description="Of emails_sent, the ones a sequence sent.")
    email_opens: int
    last_opened_at: UtcDatetime | None
    replies: int
    calls: int
    connected_calls: int
    linkedin_touches: int
    whatsapp_touches: int
    last_touch_at: UtcDatetime | None


class ManualEmail(BaseModel):
    status: str | None
    last_at: UtcDatetime | None
    count: int


class ProspectSequences(BaseModel):
    current: EnrollmentView | None
    past: list[EnrollmentView]
    blocked: str | None = Field(description="Why they can't be enrolled now (do not contact, opted out, …), if so.")
    can_enroll: bool
    engagement: Engagement
    manual_email: ManualEmail | None = Field(description="The last email a rep logged by hand, and how many they've logged.")
    earlier_ai_drafts: list[LegacyDraft] = Field(description="AI drafts written before sequences were rebuilt; read-only.")


class PersonRow(BaseModel):
    enrollment_id: uuid.UUID
    prospect: PersonRef
    title: str | None
    account: str | None
    status: str
    status_label: str
    waiting_note: str | None = Field(None, description="For someone who hasn't started: why, when it isn't room (Not a fit, an account on hold, a campaign that isn't live, a start date). Empty when room is all they wait for, or they've started.")
    step: int
    total: int
    next_label: str | None
    next_at: UtcDatetime | None
    sender: PersonRef | None
    stop_label: str | None
    replied_at: UtcDatetime | None
    reply_tone: str | None
    enrolled_at: UtcDatetime


class PeoplePage(BaseModel):
    items: list[PersonRow] = Field(description="One page of the people, newest first.")
    counts: PeopleCounts = Field(description="How many at each state for the people picked (all, mine, or by AE, SDR or rep), across everyone, not just this page.")
    total: int = Field(0, description="How many people match the state, search and picks: the size of the whole list this page is cut from.")


class StepResult(BaseModel):
    number: int
    kind: str
    summary: str
    reached: int
    done: int
    waiting: int = Field(0, description="Still to do: scheduled, waiting for a person, or a manual LinkedIn task that's open.")
    skipped: int
    replies: int
    meetings: int
    bounced: int
    variants: dict[str, dict[str, int]] = Field(description='{"A": {"sent": …, "replies": …}, "B": …} when the step tests two versions.')


class Results(BaseModel):
    enrolled: int
    people: PeopleCounts
    replied: int
    positive: int
    meetings: int
    bounced: int
    opted_out: int
    automatic_touches: int
    manual_touches: int
    steps: list[StepResult]


class PreviewIn(BaseModel):
    prospect_id: uuid.UUID | None = None
    start_at: datetime | None = None
    draft: bool = Field(True, description="Preview the draft being edited (when there is one) rather than the live version.")


class PreviewWritten(BaseModel):
    """What the writer wrote for this step and this person when the rep asked (outreach.draft_preview). An example: the real draft is written nearer its day."""

    status: Literal["writing", "written", "failed"]
    subject: str | None = None
    body: str | None = None
    note: str | None = Field(None, description="Why there's nothing: the writer's own reason, or that it didn't answer.")
    asked_at: UtcDatetime


class PreviewWriteIn(BaseModel):
    prospect_id: uuid.UUID
    numbers: list[int] | None = Field(None, max_length=50, description="The step numbers to write. Left out: every step the writer writes.")
    draft: bool = True


class PreviewItem(BaseModel):
    number: int
    kind: str
    drafted: bool = Field(False, description="The writer writes this step for each person, so there are no words of its own to show.")
    goal: str | None = Field(None, description="For a step the writer writes: what it's asked to do.")
    written: PreviewWritten | None = None
    summary: str
    at: UtcDatetime | None
    local: str | None = Field(description='When, in their time: "Tue 4 Nov, 10:12".')
    subject: str | None
    body: str | None
    skipped: str | None = Field(description="Why this step wouldn't happen for them.")
    missing: list[str]


class Preview(BaseModel):
    person: str
    timezone: str
    items: list[PreviewItem]
    real: bool = Field(False, description="A real prospect was picked, so the writer can be asked for them.")
    thin: list[str] = Field(default_factory=list, description="What the writer has little of for this person, shown in orange.")
    writes_left: int = Field(0, description="How many more previews this rep can have written this hour.")
    write_blocked: str | None = Field(None, description="Why the writer can't be asked right now.")


class RunEdit(BaseModel):
    subject: str | None = Field(None, max_length=300)
    body: str = Field(max_length=20000)


class DraftRequest(BaseModel):
    run_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class DraftEstimate(BaseModel):
    runs: int
    estimate_usd: float


class Holiday(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    name: str = Field(max_length=100)
    region: Literal["all", "americas", "europe", "india", "apac"] = "all"


class SendingSettings(BaseModel):
    daily_cap: int = Field(ge=1, le=500)
    window_start: str = Field(pattern=r"^\d{2}:\d{2}$")
    window_end: str = Field(pattern=r"^\d{2}:\d{2}$")
    days: list[int]
    min_gap_minutes: int = Field(ge=1, le=60)
    max_gap_minutes: int = Field(ge=1, le=120)
    recent_contact_days: int = Field(ge=0, le=90)
    reply_scope: Literal["person", "company"]
    bounce_pause_rate: float = Field(ge=0.005, le=0.5)
    holidays: list[Holiday]


class MailboxHealth(BaseModel):
    sender: PersonRef
    connected: bool
    sent_7d: int
    bounced_7d: int
    bounce_rate: float
    paused: bool


class SendingView(BaseModel):
    settings: SendingSettings
    bounce_min_sends: int = Field(description="Sends in the week before a mailbox can be paused for bounces. Set in Settings > Outreach.")
    paused_senders: list[uuid.UUID]
    mailboxes: list[MailboxHealth]
    can_edit: bool
