"""Deal alerts: the rules, words and small readers of the engine (ported from the v14 mock Data validated on production, 10 Nov 2026)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
DAYS = 7
WORKSPACE = "sales"                                   # the Partnerships workspace gets its own rules later
OUR_DOMAINS = frozenset({"beacon.li", "beaconli.com", "beaconli.co", "beaconai.co"})   # gtm/platform/domains.py: the team's mail and the outreach domains reps rotate through
TEST_PROSPECT = re.compile(r"^[^+@]+\+(?:testprospect[0-9]*|tp[0-9]+)@beacon\.li$", re.I)
NOISE_LOCAL = {"noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "bounce", "notification", "notifications", "newsletter", "marketing", "campaign", "broadcast", "unsubscribe", "alerts"}
NOISE_SUB = {"email", "emails", "mail", "mailer", "mailing", "e", "em", "send", "sending", "sender", "smtp", "mg", "sg", "news", "newsletter", "marketing", "mkt", "campaign", "campaigns", "reply", "replies", "bounce", "bounces", "notify", "notification", "notifications", "click", "clicks", "link", "links", "list", "lists", "cmail", "ccsend", "events"}
WAITING_MAX_DAYS = 14        # an ask older than this is not shown as "waiting" without a reply check
CLOSED = ("closed_won", "closed_lost", "closed", "churned", "not_a_fit", "nurture", "cold", "on_hold", "backlog")
NEEDS_OWNER_WHY = ("owned only by a Partnerships person", "the deal has no owner", "the only Sales owner is an SDR and the deal is past the SDR's stages")
EARLY = ("new_stage_18", "reprospect", "prospect", "discovery_scheduled", "demo_scheduled")   # the SDR's stages: only here can the SDR own a step


def day(when, now=None):
    """A date for a line. The year is added when it is not this year, so "371 days (last touch Nov 04)" cannot happen."""
    now = now or datetime.now()
    return f"{when:%b %d}" if when.year == now.year else f"{when:%b %d, %Y}"


def latest_slips(slips):
    """One close-date line per deal: the date moved again, so only the last move is the line (HireVue had two)."""
    last: dict = {}
    for s_ in sorted(slips, key=lambda x: x["occurred_at"]): last[s_["deal_id"]] = s_
    return last


def rep_wrote(x) -> bool:
    """A note or comment a person wrote: not a pre-meeting, import, AI or system note (a deal merge's own note is not a reason or a touch)."""
    return (x["type"] == "note" and x.get("source") in ("manual", "rep_sheet")) or (x["type"] == "comment" and x.get("source") == "manual")


def note_after(acts, deal_id, after):
    """When a note or comment was first added after ``after`` (the reason the close date moved may be there), else None."""
    return min((x["created_at"] for x in acts if x["deal_id"] == deal_id and x["type"] in ("note", "comment") and rep_wrote(x) and x["created_at"] > after), default=None)


def thread_after(acts, deal_id, due_at):
    """The newest CLIENT email after the next step's due date: the plan may be in that thread. Our own chase emails are not the thread moving on (Iptor)."""
    return max((x for x in acts if x["deal_id"] == deal_id and x["created_at"] > due_at and client_email(x)), key=lambda x: x["created_at"], default=None)


def stale_reason(c, d, latest_touch, stall, now, has_meeting):
    """At posting time: why a line is no longer true on the live data, or None. The same sources the cross-check reads."""
    k = c["kind"]
    if k in ("quiet", "reprospect_idle") and c.get("quoted") is not None and latest_touch > c["quoted"]:
        return f"a touch on {day(latest_touch, now)} is newer than the last touch the line quotes ({day(c['quoted'], now)})"
    if k == "overdue_step":
        due = d["next_step_due_at"]
        if not due or due >= now or (d["next_step_updated_at"] or datetime.min) > due: return "the next step was updated, or its date moved, since the line's date"
    if k == "close_slip" and c["state"] and d["close_date"] and d["close_date"] >= now.date(): return "the close date is no longer in the past"
    if k == "behind" and d["stage"] in stall and (not d["stage_entered_at"] or (now - d["stage_entered_at"]).days <= stall[d["stage"]]): return "the deal is no longer behind for its stage"
    if k == "no_next" and ((d["next_step"] or "").strip() or has_meeting): return "a next step or a booked meeting exists now"
    return None


def pick_owner(d, c_owner, kind, users, partner_people, rakesh_id):
    """(the one person to tag, None) or (None, why not). The AE, except where the SDR owns the thing: a reply or booking in the SDR's stages, a step the SDR set there.

    The SDR is tagged ONLY in the SDR's stages (EARLY), and for an unworked MQL lead. Past them, an SDR is never the fallback for an AE who is a Partnerships person
    or missing (Arisglobal, Vitaledge: tagged Mahesh, who had nothing to do on them): the deal goes to John's "no Sales owner to tell" list so ownership gets fixed."""
    sdr_ok = d["stage"] in EARLY or kind == "mql_unworked"
    want_sdr = sdr_ok and (c_owner == "sdr" or (c_owner == "reply" and d["stage"] in EARLY))
    wanted = [d["sdr_id"], d["ae"]] if want_sdr else [d["ae"], d["sdr_id"]]
    named = [p for p in wanted if p in users]
    eligible = [p for p in named if p != d["sdr_id"] or sdr_ok or p == d["ae"]]
    pick = next((p for p in eligible if p not in partner_people and p != rakesh_id), None)
    if pick: return users[pick], None
    if any(p in partner_people for p in named): return None, "owned only by a Partnerships person"
    if rakesh_id in named: return None, "Rakesh is not in this channel"
    if named: return None, "the only Sales owner is an SDR and the deal is past the SDR's stages"
    return None, "the deal has no owner"
NO_QUIET_STAGES = ("reprospect", "new_stage_18")      # the CRM's own list of stages with no momentum check
# Reprospect and the Marketing Lead (MQL) stage (key new_stage_18, never shown to people) are not worked like a deal: no close-date, next-step, no-next or behind-schedule
# hygiene there (Rakesh, 9 Nov). Parked stages (nurture, cold, on hold, backlog) come back through qualification and are never alerted.
# Instead one weekly clean-up with a rule of its own for each (campaigns are not read: touches only).
HYGIENE_OFF = ("reprospect", "new_stage_18")
REPROSPECT_IDLE_DAYS = 30   # a Reprospect deal with no touch from either side for this long, or whose re-engage date has arrived
MQL_UNWORKED_DAYS = 3       # a Marketing Lead (MQL) with no owner, or no touch within this many days of becoming a lead
ORDER = ["new_stage_18", "reprospect", "prospect", "discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop", "closed_won"]
BACKFILL = ("activity_backfill", "current_state_backfill")
QUIET_DAYS = {"discovery_scheduled": 5, "discovery_done": 5, "demo_scheduled": 5, "demo_done": 5, "qualified_lead": 7}   # all other open stages: 10
QUIET_DEFAULT = 10
LAST_TOUCH_TYPES = ("email", "call", "meeting", "transcript", "linkedin", "whatsapp", "note", "comment")   # every touch for "last touch": emails in and out, calls, notes and comments, meetings, a task done
TOUCH_TYPES = ("email", "call", "meeting", "transcript", "linkedin", "whatsapp")   # the engagement module's touches (not notes or comments)
SHOWN = 5             # lines per person in one post; the rest is "and N more", linked
DELAY_MINUTES = 45    # a reply or a booked meeting waits this long (30 to 60, a setting) and posts only if nobody has acted
MEETING_HOURS = 6     # "meeting booked" is only news for this long after it was booked, and only for a deal's first meeting
AHEAD_DAYS = 14      # a meeting booked within this many days covers an overdue next step: no alert
BULK_MEETINGS = 15    # this many meetings created in one minute is a bulk sync, not people booking
# John is tagged after this many business hours (weekends skipped, Pacific): 24 = the next business day. Nobody is tagged after John.
WAIT_HOURS = 4        # a client who wrote to us and has had no reply after this many business hours is "waiting on you" (a setting)
FYI_DAYS = 5          # a move by John or Rakesh is told once, as an FYI, for this long after it happened (live use: 2 days; the mock runs 5 so Luminance is visible)
NOT_HELD = ("cancelled", "canceled", "rescheduled", "no_show")   # the Engagement module's own list: these never count as a meeting
ESCALATE_JOHN = {"waiting": 8, "meeting": None, "stage_back": 48, "stage": None, "quiet": 72, "close_slip": 48, "overdue_step": 48, "no_next": 96, "behind": 96, "reprospect_idle": None, "mql_unworked": None, "fyi": None}
# In severity order: a deal with several things shows the first one, and mentions the rest.
LABEL = {"waiting": "Client waiting on you", "overdue_step": "Overdue next step", "quiet": "No activity", "close_slip": "Close date", "no_next": "No next step or meeting",
         "behind": "Behind for its stage", "reprospect_idle": "Reprospect idle", "mql_unworked": "MQL not worked", "stage_back": "Deal moved back or lost", "meeting": "New meeting booked", "stage": "Stage change", "fyi": "FYI"}
ALSO = {"waiting": "client waiting", "overdue_step": "next step overdue", "quiet": "no activity", "close_slip": "close date", "no_next": "no next step or meeting",
        "behind": "behind for its stage", "reprospect_idle": "reprospect idle", "mql_unworked": "MQL not worked", "stage_back": "moved back", "meeting": "meeting booked", "stage": "stage changed", "fyi": "FYI"}
# The daily post's tiers (Rakesh, 9 Nov): 1 a client waiting on us, 2 deals really stalled in the active stages (state lines), 3 events told once.
ACTIVE_STATE_STAGES = ("discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop")
STATE_KINDS = ("overdue_step", "quiet", "close_slip", "no_next", "behind")
# John is tagged only for a client waiting (8 business hours) and for an active-stage state past a HARD limit (a proposal; settings in the build):
QUIET_HARD_DAYS = 14        # no activity for this many days
OVERDUE_HARD_DAYS = 7       # a next step overdue this many calendar days (about 5 business days)
CLOSE_HARD_DAYS = 14        # a close date passed this many days ago
BEHIND_HARD_FACTOR = 2      # in the stage for this many times its usual time
WEEKLY = ("reprospect_idle", "mql_unworked")   # told in the weekly clean-up, not in the daily post
POST_DEMO = ("discovery_done", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop")
# How long a deal usually stays in a stage, in calendar days, before it is "behind". ASSUMPTION: Data replaces these with the sales plan's own
# stall days (Settings > Plan) by passing --stall-json '{"demo_done": 14, ...}'; the Day review's "stage stuck" uses that setting.
STALL_DAYS = {"discovery_scheduled": 14, "discovery_done": 14, "demo_scheduled": 14, "demo_done": 14, "qualified_lead": 21, "poc_agreed": 21, "poc_wip": 30, "poc_done": 21, "commercial_negotiation": 30, "msa_review": 30, "workshop": 30}
# The same reading as gtm/modules/engagement/asks.py: what makes a client's email wait on an answer.
NOTICES = ("new time proposed", "invitation:", "updated invitation", "accepted:", "declined:", "tentatively accepted", "canceled event", "cancelled event", "invitation from google calendar")
SHORT = 30
ASK = re.compile(r"(\?|please (send|share|provide|sign|review|confirm|resend|forward|find|check|let)|can you|could you|would you|need (you|to|a|the)|we need|"
                 r"(sign|signed|signing|nda|msa|redline|security (review|questionnaire)|invoice|w-?9|order form|sow)\b)", re.I)
QUOTE = re.compile(r"(\bOn .{5,80} wrote:|^>|-{3,}\s*Original|\bFrom:\s)", re.I | re.M)
ADDRESS = re.compile(r"\S+@\S+|https?://\S+")


def add_business_hours(start: datetime, hours: float) -> datetime:
    """Weekend hours don't count. Start and result are naive UTC; weekends are judged in Pacific."""
    t, left = start, hours
    while left > 0:
        local = t.replace(tzinfo=timezone.utc).astimezone(PT)
        t += timedelta(hours=1)
        if local.weekday() < 5:
            left -= 1
    return t


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def waited(hours: int) -> str:
    return f"{hours} hours" if hours < 24 else "1 business day" if hours == 24 else f"{hours // 24} business days"


STAGE_LABELS = {"new_stage_18": "Marketing Lead (MQL)"}   # the stage's label everywhere a person reads it; its key is never shown


def nice(stage: str | None) -> str:
    return STAGE_LABELS.get(stage or "", (stage or "new").replace("_", " ").title())


def pt(at: datetime) -> str:
    return f"{at.replace(tzinfo=timezone.utc).astimezone(PT):%a %b %d %H:%M} PT"


def addr_of(value) -> str:
    found = re.findall(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}", str(value or ""))
    return found[0].lower() if found else ""


def ours(value) -> bool:
    """Whose address: the team's mail and every outreach domain (the same list the Engagement module uses), a test prospect excepted."""
    address = addr_of(value)
    return bool(address) and not TEST_PROSPECT.match(address) and address.rsplit("@", 1)[1] in OUR_DOMAINS


def bulk(value) -> bool:
    address = addr_of(value)
    if not address: return False
    local, domain = address.split("@", 1)
    return local.split("+")[0] in NOISE_LOCAL or bool(set(domain.split(".")[:-2]) & NOISE_SUB)


def client_email(x) -> bool:
    """Whether an email row is the CLIENT's message, by the Engagement module's rules: a reply it filed as one (Instantly's poller writes our address on
    their replies), or mail from outside our domains that isn't bulk. Our own sends, outreach-domain sends and mail between teammates never are."""
    if x["type"] != "email": return False
    event = (x.get("event_type") or "").strip().lower()
    if event == "reply_received" or (x.get("source") or "").lower() == "email_reply": return True
    if event not in ("", "email_sent"): return False   # opens, clicks, bounces
    sender = x["email_from"]
    return bool(sender) and not bulk(sender) and not ours(sender)


def is_ack(subject: str | None, body: str | None) -> bool:
    """A calendar notice, or a short message with no ask: the client's touch, but nothing to answer. No body to read: not an ack."""
    lowered = (subject or "").strip().lower()
    if any(lowered.startswith(p) or lowered.startswith("re: " + p) for p in NOTICES):
        return True
    if not body:
        return False
    fresh = QUOTE.split(body, 1)[0]
    return len(fresh.split()) <= SHORT and not ASK.search(fresh)


def ask_of(body: str) -> str | None:
    """The ask in a reply, as a short phrase, or None when it is only a thank-you or an acknowledgement. Addresses and links are dropped,
    and so is a greeting (a name). This is the mock's stand-in for a classifier: the count of replies read and kept is printed."""
    text = " ".join(ADDRESS.sub("", body or "").split())
    text = " ".join(ADDRESS.sub("", QUOTE.split(body or "", 1)[0]).split())   # the quoted thread (often our own outreach) isn't theirs
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if ASK.search(sentence) and len(sentence.split()) >= 4:
            sentence = re.sub(r"^(hi|hello|hey|dear)\b[^,]{0,30},\s*", "", sentence.strip(), flags=re.I)
            sentence = re.sub(r"^(thanks|thank you)[,!. ]+", "", sentence, flags=re.I)
            return sentence[:90].rstrip(" ,;") or None
    return None


VERBS = {"send": "Send it", "share": "Share it", "schedule": "Schedule it", "book": "Book it", "follow": "Follow up", "call": "Make the call", "email": "Send the email",
         "get": "Get it", "collect": "Get it", "confirm": "Confirm it", "review": "Finish the review", "prepare": "Prepare it", "draft": "Draft it", "check": "Check it"}


def step_phrase(step: str) -> str:
    """The step as a short phrase without names: the first words, a capitalised word after the first is dropped (a person), and no dangling preposition."""
    words = (step or "").replace("\n", " ").split()
    kept = [w for i, w in enumerate(words[:6]) if i == 0 or not w[:1].isupper()][:4]
    while kept and kept[-1].lower().strip(",.") in ("from", "with", "to", "for", "and", "of", "by", "on", "at"):
        kept.pop()
    return " ".join(kept) + ("..." if len(words) > len(kept) else "")


TASK_VERBS = {"send", "share", "schedule", "book", "follow", "call", "email", "get", "collect", "confirm", "review", "prepare", "draft", "check", "set", "arrange", "update", "ask",
              "request", "introduce", "connect", "present", "create", "finalize", "finalise", "provide", "gather", "reach", "chase", "sign", "negotiate", "set up"}


def step_ask(step: str) -> str:
    """What to do about an overdue step, in its own words: the verb and what it is about (no names), or, when it doesn't read as a task,
    to update or close it. Never a bare 'do it'."""
    first = ((step or "").split() or [""])[0].lower().strip(",.:")
    if first in TASK_VERBS:
        phrase = step_phrase(step).rstrip(".")
        return f"{phrase[:1].upper()}{phrase[1:]}, or move its date." if phrase else "Update or close the next step."
    return "Update or close the next step."



def event_key(kind: str, deal_id, at: datetime, owner: str) -> str:
    """What an event is, so it is told once: its kind, the deal, when it happened and whom it is for."""
    return f"{kind}:{deal_id}:{at.isoformat()}:{owner}"
