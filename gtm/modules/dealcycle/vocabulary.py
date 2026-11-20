"""The deal cycle's words and numbers (spec 33). Agent logic and the writing itself live in Studio and Settings → Prompts."""
from __future__ import annotations

SLOT = "deal_cycle"
SINGLE_SLOT = "deal_cycle.single"
# Partnerships' own deal assistant (46.12): a partner deal's runs use it, once an admin turns it on, and never the sales one.
PARTNER_SLOT = "partner.deal_cycle"
PARTNER_SINGLE_SLOT = "partner.deal_cycle.single"
SLOTS = (SLOT, SINGLE_SLOT, PARTNER_SLOT, PARTNER_SINGLE_SLOT)
WHOLE_SLOTS = (SLOT, PARTNER_SLOT)
SINGLE_SLOTS = (SINGLE_SLOT, PARTNER_SINGLE_SLOT)


def slot_for(deal_workspace: str | None, *, single: bool = False) -> str:
    """The deal assistant for a deal in its workspace."""
    if deal_workspace == "partner":
        return PARTNER_SINGLE_SLOT if single else PARTNER_SLOT
    return SINGLE_SLOT if single else SLOT

BOOKED = "meeting_booked"
BRIEF_REFRESH = "brief_refresh"
ENDED = "meeting_ended"
REPLY = "reply_received"
WATCH = "deal_watch"
REFRESH = "refresh"
LOST = "closed_lost"
FOLLOWUP = "day_before"
EVENTS = (BOOKED, BRIEF_REFRESH, ENDED, REPLY, WATCH, REFRESH, LOST, FOLLOWUP)

# The prompts a run might need, so the payload stays small.
_ALWAYS = ("deal.deal_note",)
_REPLIES = ("deal.thanks_answers", "deal.reschedule_confirm", "deal.reschedule_options", "deal.cancelled")
_DOCUMENTS = ("deal.custom_onepager", "deal.tech_answers", "deal.roi_prefill", "deal.roi_model", "deal.before_after", "deal.pilot_proposal", "deal.mandate_questionnaire", "deal.delivery_handoff")
EVENT_PROMPTS: dict[str, tuple[str, ...]] = {
    BOOKED: (*_ALWAYS, "deal.brief", "deal.brief_highlights", "deal.intro_email"),
    BRIEF_REFRESH: (*_ALWAYS, "deal.brief", "deal.brief_highlights"),
    ENDED: (*_ALWAYS, "deal.mom", "deal.next_meeting_prep", *_DOCUMENTS),
    REPLY: (*_ALWAYS, *_REPLIES, "deal.mom"),
    WATCH: (*_ALWAYS, "deal.next_meeting_prep"),
    REFRESH: (*_ALWAYS, "deal.mom", "deal.next_meeting_prep", *_DOCUMENTS),
    LOST: _ALWAYS,
    FOLLOWUP: ("deal.followup_not_accepted", "deal.followup_accepted"),
}

ON_TRACK, SLOWING, STALLED = "on_track", "slowing", "stalled"
MOMENTUM = (ON_TRACK, SLOWING, STALLED)

# A draft's life. "needs_pricing" waits for John or Rakesh before the rep can send it (spec 33.3).
DRAFT, NEEDS_PRICING, APPROVED, SENDING, SENT, SKIPPED, FAILED = "draft", "needs_pricing", "approved", "sending", "sent", "skipped", "failed"
# Done by an email the rep sent from their own mailbox: not sent from here, and they can reopen it (dealcycle.emails).
SENT_GMAIL = "sent_gmail"
OPEN_DRAFTS = (DRAFT, NEEDS_PRICING)
EMAIL, INVITE = "email", "invite"

# A document's life: written by the agent, then made in Drive.
DOC_PENDING, DOC_READY, DOC_FAILED, DOC_APPROVED, DOC_SKIPPED = "pending", "ready", "failed", "approved", "skipped"
DOC, ROI = "doc", "roi_model"
ROI_KEY, BEFORE_AFTER_KEY = "deal.roi_model", "deal.before_after"

BEACON, PROSPECT = "beacon", "prospect"
OPEN, DONE, DROPPED = "open", "done", "dropped"

WAITING, FOUND, MISSING, NO_SHOW, PASTED = "waiting", "found", "missing", "no_show", "pasted"
NOTES_CHECK_MINUTES = 30
NOTES_WINDOW_HOURS = 24
MISSING_AFTER_HOURS = 2
BRIEF_MEETING_MINUTES = 60
FIRST_DEAL_STAGE, HELD_STAGE, QUALIFIED_STAGE = "demo_scheduled", "demo_done", "qualified_lead"
# A first meeting starts a deal at Discovery scheduled when it is a discovery meeting, else at Demo scheduled; once it has been held the
# deal moves to the matching "done" stage (Rakesh, 12 Nov 2026).
DISCOVERY_STAGE, DISCOVERY_HELD_STAGE = "discovery_scheduled", "discovery_done"
FIRST_DEAL_STAGES = (DISCOVERY_STAGE, FIRST_DEAL_STAGE)
# A partner deal made by a booked meeting starts at the partner pipeline's own first stage and moves to its "done" once the meeting is held (Rakesh, 14 Nov 2026).
# These are partner_stages ids, never Sales' ones; a partner deal is only ever in partner stages.
PARTNER_FIRST_STAGE, PARTNER_HELD_STAGE = "p_first_meeting_scheduled", "p_first_meeting_done"
HELD_OF = {FIRST_DEAL_STAGE: HELD_STAGE, DISCOVERY_STAGE: DISCOVERY_HELD_STAGE}
HELD_STAGES = (DISCOVERY_HELD_STAGE, HELD_STAGE)
# Sales' and the partner pipeline's first-meeting stages, each with the stage a held meeting moves it to.
HELD_OF_EITHER = {**HELD_OF, PARTNER_FIRST_STAGE: PARTNER_HELD_STAGE}
# Where a first meeting's notes move a deal on from, in either workspace.
FIRST_MEETING_STAGES = (*FIRST_DEAL_STAGES, PARTNER_FIRST_STAGE)


# Booth meetings at an event (events/accounts_booth.py). Never the start of a deal.
EVENT_MEETING = "event_meeting"


def first_stage_for(meeting_type: str | None) -> str:
    """Where a deal begins when this meeting is what created it."""
    return DISCOVERY_STAGE if (meeting_type or "").strip().lower() == "discovery" else FIRST_DEAL_STAGE
# A deal from the existing-data folder is an older deal, whenever it arrived: the deal watch covers it, and nothing's asked about it.
IMPORTED_SOURCE = "existing_import"
QUALIFY_BUSINESS_DAYS = 5
NOT_QUALIFIED_STAGES = ("nurture", "cold")
ACTIVE_RUN_STATES = ("queued", "running")
LOST_STAGE = "closed_lost"
WON_STAGE = "closed_won"
CLOSED = (WON_STAGE, LOST_STAGE, "closed", "churned", "not_a_fit", *NOT_QUALIFIED_STAGES, "on_hold", "backlog")

# Business days with no action on an item, then who hears (spec 33.8). Editable in Settings → Notifications.
DEFAULT_LADDER = (1, 3, 5, 7, 10)
AE_STEPS = 3
RAKESH_EMAIL = "rakesh@beacon.li"
# ITEM_TAG keeps "stalled" as its stored value, so reminders already running carry on.
ITEM_DRAFT, ITEM_QUALIFIED, ITEM_NOTES, ITEM_COMMITMENT, ITEM_TAG = "draft", "qualified", "missing_notes", "commitment", "stalled"
ITEM_LABELS = {ITEM_DRAFT: "A draft is waiting", ITEM_QUALIFIED: "Qualified decision pending", ITEM_NOTES: "Meeting notes are missing", ITEM_COMMITMENT: "A commitment is overdue"}

# Watch rules (spec 33.4). Guidance: the agent can override with a reason.
NO_ACTIVITY_SLOWING_DAYS = 7
NO_ACTIVITY_STALLED_DAYS = 14
# Reprospect and Marketing leads are parked: being quiet there is normal, so they're left out of what needs a push.
NO_MOMENTUM_STAGES = ("reprospect", "new_stage_18")
# Day review lists every tag but Engaged, the most pressing first.
REVIEW_TAGS = ("waiting_on_us", "gone_quiet", "chasing", "cooling", "not_started")
# My day's buyers to re-engage.
PUSH_TAGS = ("gone_quiet", "chasing", "cooling")
# Nobody on our side is acting, so the reminder ladder runs. A touch from us changes the tag, which stops its clock.
LADDER_TAGS = {"waiting_on_us": "A buyer is waiting on us", "gone_quiet": "The buyer has gone quiet", "not_started": "Nobody has started on this deal"}
NO_BUYER_BY_DAY = 21
LEGAL_STUCK_BUSINESS_DAYS = 10
DAILY_WATCH_HOUR = 6
# What makes a deal worth a run on the daily watch. Rakesh, 2026-10-31.
WATCH_QUIET_DAYS = 5
WATCH_MEETING_SOON_HOURS = 48
WATCH_JUST_ENDED_HOURS = 24
WATCH_COMMITMENT_HOURS = 24
WATCH_TIMEZONE = "America/Los_Angeles"
DRAFT_WAITING_HOURS = 24

MIN_NOTES_CHARS = 10
# What the model-facing readers take of a call's notes (the deal-cycle payload) and what a cut older row holds: unchanged, so cost and context stay as they were.
MAX_NOTES_CHARS = 40_000
# What is STORED in deal_cycle_meetings.notes_text (a Text column, no limit). Raised from 40,000 so a long call's tail is kept (the FAQ reads it); readers cap their own view.
NOTES_STORE_CHARS = 120_000
MAX_EMAIL_CHARS = 4_000
PAYLOAD_MEETINGS = 6
PAYLOAD_EMAILS = 40
PAYLOAD_ACTIVITIES = 30
WORKDAY_START, WORKDAY_END = 9, 17
SLOT_MINUTES = 30

# Bell notifications (gtm/modules/inbox/kinds.py).
BELL_BRIEF, BELL_NUDGE, BELL_NOTES, BELL_PRICING, BELL_UPDATE = "deal_brief_ready", "deal_cycle_reminder", "deal_notes_missing", "deal_pricing_approval", "deal_update_asked"
BELL_ANSWERED = "deal_update_answered"

# Answers the deal assistant writes under its own key, with no prompt of their own in the catalog: what to call one, and why it exists.
UNLISTED_PROMPTS = {"deal.reply": ("Reply to their email", "They wrote back, and this answers them.")}
