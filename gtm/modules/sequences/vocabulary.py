"""The words sequences use, in one place: step kinds, timing, conditions, statuses and why a person left."""
from __future__ import annotations

KINDS: dict[str, str] = {
    "email": "Email",
    "call": "Call",
    "linkedin": "LinkedIn",
    "whatsapp": "WhatsApp",
    "imessage": "iMessage",
    "video_pitch": "Video pitch",
    "task": "Task",
    "instantly": "Instantly campaign",
}
# Done by a person: each becomes a task on the sender's My day when it's due.
MANUAL_KINDS = frozenset({"call", "linkedin", "whatsapp", "imessage", "video_pitch", "task"})
# Sent by the rep from their own phone or app (Rakesh, 14 Nov 2026): the CRM shows the message to copy and takes the rep's word that it went.
# In a campaign you review each is a card on Review & send with Mark sent; in an older sequence it stays a task on My day.
HAND_TOUCH_KINDS = frozenset({"whatsapp", "imessage", "video_pitch"})
# The ones that go to a phone number: skipped for someone who has none.
PHONE_TOUCH_KINDS = frozenset({"whatsapp", "imessage"})
# Done by the engine when due (an email it sends itself, or a hand-off to Instantly).
AUTOMATIC_KINDS = frozenset({"instantly"})

EMAIL_MODES: dict[str, str] = {"auto": "Sent automatically", "review": "Reviewed before sending"}
WAIT_UNITS: dict[str, str] = {"business_days": "business days", "days": "days", "hours": "hours"}

# "Only if" on a step: when it doesn't hold for the person, the step is skipped and the next one follows.
CONDITIONS: dict[str, str] = {
    "has_phone": "they have a phone number",
    "has_linkedin": "they have a LinkedIn profile",
    "linkedin_connected": "their LinkedIn status says they accepted your invite",
    "no_linkedin_connection": "they haven't accepted your LinkedIn invite yet",
}
# The LinkedIn statuses a rep logs once someone has accepted (gtm.modules.prospects.vocabulary LINKEDIN_STATUSES).
LINKEDIN_CONNECTED = frozenset({"accepted", "follow_up", "meeting_booked"})

SEQUENCE_STATUSES: dict[str, str] = {"draft": "Draft", "active": "Live", "paused": "Paused", "archived": "Archived"}
ENROLLMENT_STATUSES: dict[str, str] = {
    "queued": "Waiting for room",
    "active": "In progress",
    "paused": "Paused",
    "completed": "Finished",
    "stopped": "Stopped",
    "removed": "Taken out",
    "moved_side": "The account moved between Sales and Partnerships",
}
OPEN_ENROLLMENT = ("active", "paused", "queued")

# A step run: what happened to one person at one step.
RUN_STATUSES: dict[str, str] = {
    "scheduled": "Scheduled",
    "waiting": "Waiting on you",
    "queued": "Sending now",
    "sending": "Sending",
    "attention": "Needs you",
    "sent": "Sent",
    "done": "Done",
    "skipped": "Skipped",
    "failed": "Failed",
    "bounced": "Bounced",
    "cancelled": "Not reached",
}
OPEN_RUN = ("scheduled", "waiting", "queued", "sending", "attention")
# A LinkedIn step done by hand, as a task beside the campaign. Its run is stored as skipped so later steps carry on; its task says where it really stands.
MANUAL_TASK = "manual_task"

STOP_REASONS: dict[str, str] = {
    "replied": "Replied",
    "colleague_replied": "Someone at their company replied",
    "meeting_booked": "Meeting booked",
    "deal_opened": "Deal opened on the account",
    "qualified_lead": "Deal reached Qualified lead",
    "partner_fit_confirmed": "Partner fit confirmed",
    "bounced": "Email bounced",
    "moved": "Moved to another company",
    "unsubscribed": "Opted out",
    "do_not_contact": "Do not contact",
    "not_interested": "Not interested",
    "account_disabled": "Account set aside",
    "removed": "Taken out",
    "out_of_steps": "Finished every step",
}

REPLY_TONES: dict[str, str] = {"positive": "Positive", "neutral": "Neutral", "negative": "Not interested"}

MERGE_FIELDS: dict[str, str] = {
    "first_name": "First name",
    "last_name": "Last name",
    "company": "Company",
    "title": "Title",
    "sender_first_name": "Your first name",
    "sender_name": "Your name",
    # Filled for a sequence started from an event page (sequences/event_merge.py); blank for anyone else, so a step using one is held back, never sent with a gap.
    "event_name": "Event name",
    "event_dates": "Event dates",
    "event_stand": "Our stand at the event",
    "event_pass_offer": "The pass offer for the event",
    "last_touch": "Your last touch with them",
    "deal_topic": "Their open deal's topic",
}

# The workspace's sending rules until Settings → Sequences changes them.
DEFAULT_SETTINGS: dict = {
    "daily_cap": 40,
    "window_start": "09:00",
    "window_end": "17:00",
    "days": [0, 1, 2, 3, 4],
    "min_gap_minutes": 2,
    "max_gap_minutes": 6,
    "recent_contact_days": 14,
    "reply_scope": "person",
    "bounce_pause_rate": 0.03,
    "holidays": [],
    "paused_senders": [],
}
# Campaigns' own rules (Settings → Outreach, spec section 28).
DEFAULT_OUTREACH: dict = {
    "domains": [],
    # Domains whose mailboxes are already warmed elsewhere (spec 49.8): a new outreach inbox on one starts active, warm-up waived.
    "warmed_domains": ["beaconli.com", "beaconli.co"],
    "default_sequence_id": None,
    "ps_line": "P.S. If this isn't a priority, just reply 'no thanks' and I won't follow up.",
    "window_start": "08:00",
    "window_end": "17:30",
    "days": [0, 1, 2, 3, 4],
    # Outreach per main mailbox per day across its send-as aliases (spec 49.4), and whether Partnerships may use aliases.
    "alias_mailbox_cap": 40,
    "aliases_in_partnerships": False,
    "inbox_cap": 30,
    "ramp_week_1": 15,
    "ramp_week_2": 25,
    "bounce_pause_rate": 0.02,
    # Sends in the week before the bounce rate can pause an inbox (outreach.vocabulary.HEALTH_MIN_SENDS).
    "bounce_min_sends": 50,
    "new_per_day": None,
    "send_now_outside_hours": True,
    "late_stages": ["poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review"],
    # R1.2: a deal at Demo scheduled pauses the campaigns of the people on it, Qualified lead ends the rest (outreach/deal_stage_rule.py). Off until Rakesh says.
    "pause_on_demo": False,
    # The same for Partnerships' own pipeline: Partner fit confirmed ends what is left of the Partnerships campaigns at the account. Its own switch, off until Rakesh says.
    "pause_on_partner_stage": False,
}
REPLY_SCOPES: dict[str, str] = {"person": "Only that person stops", "company": "Everyone at their company stops"}
HOLIDAY_REGIONS: dict[str, str] = {"all": "Everywhere", "americas": "The Americas", "europe": "Europe", "india": "India", "apac": "Asia-Pacific"}


def outreach_settings(conf: dict) -> dict:
    return {**DEFAULT_OUTREACH, **(conf.get("outreach") or {})}
