"""The fields of a channel's setup page (Marketing field spec 4, 21 Nov), as data: one list per section, used both to show the form and to check what is saved.

A field is a dropdown, tick boxes, on/off, short text, a number, a date or a person (or people). Options are stored as the plain values below; the page shows their labels. A value outside a field's
options is refused with a plain sentence naming the field. Nothing here sends, posts or schedules: the two automatic publish modes exist as options only so the page can show them greyed out.
Defaults that are PEOPLE (Raghav, Vinay, Harika) are never filled in: a person picker stays empty until someone chooses.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from gtm.platform.errors import Unprocessable

Opt = tuple[str, str]  # (stored value, label)


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str  # dropdown | multi | onoff | text | number | date | person | people
    options: tuple[Opt, ...] = ()
    default: Any = None
    required: bool = False
    note: str = ""
    max_len: int = 200
    disabled: tuple[str, ...] = ()  # option values shown greyed and refused (they need something that is not built)
    when: str | None = None  # shown only when this other field of the section has a value in `when_in`
    when_in: tuple[str, ...] = ()
    disabled_note: str = ""  # why the greyed choices are refused, in words (default: they need the publishing API)
    hidden: bool = False  # never shown on the page (stored values stay, nothing is validated): a field nothing reads yet and that has no reason to be on the page (Rakesh 22 Nov)
    options_by: str | None = None  # the options a person may pick depend on this other field of the section: options_map says which per value of it (greyed `disabled` options always stay, with their reason)
    options_map: tuple[tuple[str, tuple[str, ...]], ...] = ()
    implied: bool = True  # a default the page shows as picked counts as filled and is stored on the first save; False = the person must choose (the output goal: it starts real slots)
    readonly: bool = False  # shown, never saved: the value is read from somewhere else (``source`` says where, in words) and a write is refused
    source: str = ""  # a readonly field's origin, for the hint: "BeaconTrack", "Connections"


def _o(*pairs: str) -> tuple[Opt, ...]:
    return tuple((p, p) for p in pairs)


def _ov(*pairs: tuple[str, str]) -> tuple[Opt, ...]:
    return tuple(pairs)


PERIODS: tuple[Opt, ...] = (("week", "Week"), ("fortnight", "2 weeks"), ("month", "Month"), ("quarter", "Quarter"), ("year", "Year"), ("once", "Once (one slot)"))
STATUSES: tuple[Opt, ...] = (("active", "Active"), ("paused", "Paused"), ("draft", "Draft (not started)"), ("parked", "Parked"))
CHECK = {"checker": (("long", "Long-form checker"), ("social", "Social checker (not built yet)"), ("none", "None"))}  # only the long-form checker exists (content.checkers); the social one is shown greyed and refused

OUTPUT = (
    Field("units", "Units per period", "dropdown", _o("1", "2", "3", "4", "5", "6", "8", "10"), "2", True, "Pick from the list. The unit is a piece, a campaign, a play, an event, a listing or a run, depending on the channel type.", implied=False),
    Field("period", "Period", "dropdown", PERIODS, "week", True, "Together with the count: for example 2 per Week, or 1 per Quarter.", implied=False),
    Field("publish_days", "Publish days", "multi", _o("Mon", "Tue", "Wed", "Thu", "Fri"), None, False, "Slots are spread across these days. Leave empty to spread them evenly."),
    Field("create_ahead", "Create slots ahead", "dropdown", _ov(("1", "1 week"), ("2", "2 weeks"), ("3", "3 weeks"), ("4", "4 weeks"), ("8", "8 weeks")), "2", False, "How far in advance Plan shows empty slots."),
    Field("starts_on", "Starts on", "date", (), None, True, "No slots before this date."),
    Field("ends", "Ends", "dropdown", _ov(("none", "No end date"), ("date", "Pick a date")), "none"),
    Field("ends_on", "End date", "date", (), None, False, "", when="ends", when_in=("date",)),
    Field("skip_holidays", "Skip company holidays", "onoff", (), True, False, "Slots that fall on a holiday move to the next working day."),
)
# A project is a one-off: its output goal is one slot ("Once"), preselected, with only the start date to choose. The slots-ahead, publish days and end of a recurring goal do not apply.
PROJECT_OUTPUT = (
    Field("units", "Units per period", "dropdown", _o("1"), "1", True, "A project is made once."),
    Field("period", "Period", "dropdown", PERIODS, "once", True, "Once: one slot, on the start date."),
    Field("starts_on", "Starts on", "date", (), None, True, "The date of the one slot."),
    Field("skip_holidays", "Skip company holidays", "onoff", (), True, False, "A slot that falls on a holiday moves to the next working day."),
)
PROJECT_TYPE = "project"
PEOPLE = (
    Field("researcher", "Researcher", "person", (), None, False, "Reviews research. Needed only when a research step is used."),
    Field("approvers", "Approver", "people", (), None, True, "The first one is the channel's approver. Events, ABM and paid add a reviewer for account lists or spend."),
    Field("backup", "Backup", "person", (), None, False, "Takes over when the owner is away."),
    Field("escalate_after", "Escalate when a step is late by", "dropdown", _ov(("1", "1 business day"), ("2", "2 business days"), ("3", "3 business days"), ("5", "5 business days")), "2"),
    Field("escalate_to", "Escalate to", "person"),
)
CONTENT = (
    Field("piece_type", "Piece type", "dropdown", _ov(("article", "Article"), ("page", "Page"), ("social_post", "Social post"), ("email_issue", "Email issue"), ("video_script", "Video script"), ("short_answer", "Short answer"), ("account_page", "Account page")), None, True),
    Field("editor", "Editor", "dropdown", _ov(("rich", "Rich text"), ("plain", "Plain text")), "rich", True, "Rich text reuses the editor already in the CRM (TipTap)."),
    Field("required_fields", "Required fields", "multi", _o("Title", "Body", "Meta description", "Slug", "Cover image", "Attachments", "Call to action", "Sources"), None, False, "A piece cannot be sent for review until each ticked field is filled."),
    Field("allow_attachments", "Allow attachments", "onoff", (), False, False, "Shows the attach area in the editor."),
    Field("attachment_types", "Attachment types", "multi", _o("Images", "PDF", "Video link"), None, False, "Only when attachments are allowed.", when="allow_attachments", when_in=("true",)),
    Field("max_length", "Maximum length (characters)", "number", (), None, False, "The editor shows a live count and blocks sending when over."),
    Field("voice", "Voice", "dropdown", _ov(("beacon", "Beacon voice"), ("founder", "Founder voice"), ("customer_story", "Customer-story voice")), None, True, "The agent writes in this voice."),
    Field("checker", "Checker", "dropdown", CHECK["checker"], "long", False, "Runs before author review. Failures show in the piece page.", disabled=("social",), disabled_note="the social checker is not built yet."),
    Field("default_cta", "Default call to action", "dropdown", _ov(("demo", "Book a demo"), ("guide", "Read the guide"), ("subscribe", "Subscribe"), ("none", "None"))),
    Field("internal_links", "Internal links at least", "dropdown", _o("0", "1", "2", "3", "5"), "2"),
    Field("framer_collection", "Framer collection", "text", (), None, False, "Framer pieces only. Maps the piece to its collection in Framer."),
    Field("byline", "Byline", "dropdown", _ov(("author", "The author"), ("founder", "A founder"), ("company", "The company")), "author", when="piece_type", when_in=("social_post",)),  # a byline is for a social (LinkedIn author) post only
    Field("cta_link", "Call-to-action link", "text", (), None, False, "Where the call to action points.", 500),
    Field("sources_required", "Sources required", "onoff", (), True, False, "Every factual claim needs a source before approval."),
)
LINKEDIN = ("LinkedIn profile", "LinkedIn company page")
POSTED_BY_HAND = ("Framer", *LINKEDIN, "YouTube", "Reddit", "Internal chat space", "Other (manual)")  # Brevo only stages a draft: nobody marks a post
MODES = (("Framer", ("draft",)), ("Brevo", ("draft",)), *((d, ("hand_off",)) for d in (*LINKEDIN, "YouTube", "Reddit", "Internal chat space", "Other (manual)")))  # the publish modes each destination supports today (the two automatic modes stay greyed for all)
DESTINATION = (
    Field("destination", "Destination", "dropdown", _o("Framer", "Brevo", "LinkedIn profile", "LinkedIn company page", "YouTube", "Reddit", "Internal chat space", "Other (manual)"), None, True),
    Field("profiles", "Allowed profiles", "multi", _o("Rakesh's profile", "Co-founder's profile", "Company page"), None, False, "LinkedIn only. The author chooses one per post.", when="destination", when_in=LINKEDIN),
    Field("publish_mode", "Publish mode", "dropdown", _ov(("draft", "Stage as a draft; a person publishes"), ("hand_off", "Hand-off: copy the text and open the site"), ("schedule", "Schedule and post automatically (needs the publishing API)"),
                                                          ("auto", "Post automatically when approved (needs the publishing API)")), None, True, "The last two stay greyed out until the publishing API is approved.", disabled=("schedule", "auto"), options_by="destination", options_map=MODES),
    Field("preferred_time", "Preferred time", "dropdown", _ov(("morning", "Morning (9 to 11)"), ("midday", "Midday (12 to 2)"), ("afternoon", "Afternoon (3 to 5)"), ("none", "No preference")), "morning", hidden=True),  # hidden until scheduling exists (M-2.16): stored, read by nothing
    Field("time_zone", "Time zone", "dropdown", _o("Asia/Kolkata", "America/Los_Angeles", "America/New_York"), "Asia/Kolkata", hidden=True),
    Field("marked_posted", "Marked as posted", "dropdown", _ov(("detected", "Detected automatically (live-page check)"), ("person", "A person marks it posted")), "person", False, "Framer can be detected: the CRM checks hourly whether the page answers.", when="destination", when_in=POSTED_BY_HAND),
    Field("live_pattern", "Live address pattern", "text", (), None, False, "Framer only. Used by the live-page check.", 500, when="destination", when_in=("Framer",)),
    Field("tell_posted", "Tell when posted", "people"),
)
RESEARCH = (
    Field("sources", "Sources", "multi", _o("Search Console queries", "GA4 pages", "AI-answers data", "SEO ideas job", "Call themes", "FAQ suggestions", "G2 reviews", "Competitor claims", "Approved facts"),
          ["Search Console queries", "AI-answers data", "SEO ideas job", "Call themes"], False, "Each source must be connected under Workflows, Connections."),
    Field("min_impressions", "Minimum impressions for a query", "dropdown", _o("50", "100", "250", "500"), "100"),
    Field("suggestions", "Suggestions per slot", "dropdown", _o("3", "5", "8", "10"), "5"),
)
NOTIFICATIONS = (
    Field("send_by", "Send by", "multi", _ov(("crm", "In the CRM"), ("email", "Email"), ("chat", "Chat space")), ["crm"]),
    Field("digest", "Digest", "dropdown", _ov(("none", "None"), ("daily", "Daily at 9:00"), ("weekly", "Weekly on Monday")), "none"),
    Field("chat_space", "Chat space", "text", (), None, False, "Only when Chat space is ticked.", 200, when="send_by", when_in=("chat",)),
)
AI_TRACKING = (  # Phase 2 pilot: ONLY what works. Prompts and answers live in BeaconTrack; this channel reads them (nothing is typed twice)
    Field("prompts_watched", "Prompts watched", "text", (), None, False, "Read-only here. The prompts live in BeaconTrack.", readonly=True, source="BeaconTrack"),
    Field("read_every", "Read every", "text", (), "Week", False, "Read-only: BeaconTrack is read once a week.", readonly=True, source="BeaconTrack"),
    Field("engines", "Engines", "multi", _o("ChatGPT", "Claude", "Google AI Overviews", "Perplexity", "Gemini"), ["ChatGPT", "Claude", "Google AI Overviews"], False, "Ticked engines are the ones the monitor reads.",
          disabled=("Perplexity", "Gemini"), disabled_note="Perplexity and Gemini are not in BeaconTrack today."),
    Field("competitors", "Competitors tracked", "text", (), None, False, "Used to tell \"cited for a competitor and not for Beacon\". Required for the gap rule: without it no gaps are found.", 300),
    Field("gap_is", "A gap is", "dropdown", _ov(("competitor_only", "Cited for a competitor and not for Beacon")), "competitor_only", False, "Each gap shows on the citations screen with an Add to Plan button."),
    Field("prompts", "Tracked prompts", "dropdown", _o("10", "20", "50", "100"), "20", hidden=True),  # not a setting: the prompts are BeaconTrack's (kept so an older saved value stays)
    Field("check", "Check", "dropdown", _ov(("daily", "Daily"), ("weekly", "Weekly")), "weekly", hidden=True),  # not a setting: BeaconTrack is read weekly
)
# The Audit section (technical SEO and site fixes): ONLY what works. Not shown on purpose: Fortnightly, "Re-check after N days", a Daily check, the Checks list, "Findings go to" (none of them is built).
AUDIT = (
    Field("property", "Search Console property", "text", (), None, False, "Change it in Connections, not here.", readonly=True, source="Connections"),
    Field("run", "Run", "dropdown", _ov(("weekly", "Weekly on Monday"), ("monthly", "Monthly")), "weekly", False, "When the audit runs by itself."),
    Field("min_severity", "Show findings at least", "dropdown", _ov(("low", "Low"), ("medium", "Medium"), ("high", "High")), "medium", False, "Findings below this are kept but not turned into tasks."),
    Field("fix_owner", "Fix owner", "person", (), None, True, "Gets each finding first. The person a fix task is made for."),
)
COMMUNITIES = (
    Field("where", "Where", "multi", _o("Reddit", "LinkedIn groups", "Slack communities", "Other forums"), None, False, "Reddit access is blocked until our access request is approved."),
    Field("finding", "Finding threads", "dropdown", _ov(("agent", "The agent suggests threads"), ("author", "The author finds threads")), "agent"),
    Field("per_week", "At most per week", "dropdown", _o("2", "5", "10"), "5"),
    Field("disclosure", "Disclosure", "dropdown", _ov(("always", "Always say we are Beacon"), ("asked", "Only when asked")), "always"),
    Field("thread_link", "Link to the thread", "text", (), None, False, "Required when marking an answer posted.", 500),
)
PROJECT = (
    Field("deliverable", "What is being made", "text", (), None, False, "The one-off deliverable, for example a calculator page or a report.", 300),
    Field("launch_on", "Launch date", "date", (), None, False, "When it goes live."),
    Field("work_link", "Link to the work", "text", (), None, False, "Where the work is tracked or drafted.", 500),
)
IDENTITY = (Field("what_for", "What it is for", "text", (), None, False, "Up to 200 characters."),)

# Fields the page does not show until what they feed is built (Rakesh's channel-settings audit, 22 Nov): stored values stay and nothing is validated. A section left with no field at all is not listed.
HIDDEN: frozenset[tuple[str, str]] = frozenset({
    ("People", "backup"), ("People", "escalate_after"), ("People", "escalate_to"),  # until escalation exists (the overdue ladder is the only one)
    *(("Notifications", k) for k in ("send_by", "digest", "chat_space")),  # notifications are in-app only today; the one chat space name lives under Destination
    ("Content template", "checker"),  # not a setting: the page shows the agent of the channel's Review step (agent action checker), read only
    *(("AI-answers tracking", k) for k in ("prompts", "check")),  # not settings: the prompts are BeaconTrack's and it is read weekly
})


def shown(section: str, f: Field) -> bool:
    return not f.hidden and (section, f.key) not in HIDDEN


# A whole section that applies only while the channel has a step of this agent action (Research inputs only when Research is a step): the page leaves it out of the rail otherwise; what is saved stays.
SECTION_NEEDS_STEP: dict[str, str] = {"Research inputs": "research"}

# Fields that are saved but that nothing reads yet (checked against the code that consumes the setup): the page shows them with a muted "Saved, not active yet" tag so nobody assumes they work.
INACTIVE: frozenset[tuple[str, str]] = frozenset({
    ("Identity", "what_for"),
    ("People", "backup"), ("People", "escalate_after"), ("People", "escalate_to"),
    *(("Content template", k) for k in ("allow_attachments", "attachment_types", "default_cta")),  # piece_type, voice, checker, byline, cta_link and max_length are read now (template_inputs.py, content.piece_types, content.checkers, content.piece_fields)
    *(("Destination and publishing", k) for k in ("profiles", "publish_mode", "preferred_time", "time_zone", "marked_posted", "live_pattern", "tell_posted")),
    *(("Research inputs", k) for k in ("min_impressions", "suggestions")),
    *(("Notifications", k) for k in ("send_by", "digest", "chat_space")),
    *(("Communities", k) for k in ("finding", "per_week", "disclosure", "thread_link")),
})

# Section name (as the types list them) -> its fields. The sections that have no fields here (Result goals, Workflow steps) are built from other records.
SECTIONS: dict[str, tuple[Field, ...]] = {
    "Identity": IDENTITY, "Output goal and schedule": OUTPUT, "People": PEOPLE, "Content template": CONTENT, "Destination and publishing": DESTINATION, "Research inputs": RESEARCH,
    "Notifications": NOTIFICATIONS, "AI-answers tracking": AI_TRACKING, "Audit": AUDIT, "Communities": COMMUNITIES, "Project": PROJECT,
}
STEP_KINDS = _ov(("agent", "Agent step"), ("person", "Person step"), ("approval", "Approval (checker)"), ("outside", "Outside party (customer or vendor)"))
STEP_WHO = _ov(("agent", "Agent"), ("agent_person", "Agent, then a person"), ("person", "A person"), ("outside", "Outside party"))
STEP_AGENT = _ov(("research", "Gather research sources"), ("gap", "Find citation gaps"), ("draft", "Write a draft from the brief"), ("checker", "Run the checker"), ("package", "Package for the destination"), ("audit", "Run the audit"),
                 ("live", "Check the page is live"), ("none", "None"))
STEP_STARTS = _ov(("slot", "When the slot opens"), ("previous", "When the previous step is done"), ("fixed", "On a fixed day before the publish date"))
STEP_DUE = _ov(("10", "10 business days before the publish date"), ("7", "7 business days before"), ("5", "5 business days before"), ("3", "3 business days before"), ("2", "2 business days before"), ("1", "1 business day before"), ("0", "On the publish date"))
STEP_ROUNDS = _ov(("unlimited", "Unlimited"), ("2", "2"), ("3", "3"))
STEP_RESUBMIT = _ov(("back", "Straight back to the person who sent it back"), ("through", "Through every later step again"))
MAX_STEPS = 20


def _values(options: tuple[Opt, ...]) -> set[str]:
    return {v for v, _ in options}


def _check_one(f: Field, value: Any) -> Any:
    if value is None or value == "" or value == []:
        return None
    where = f"{f.label}: "
    if f.kind == "dropdown":
        if str(value) not in _values(f.options):
            raise Unprocessable(where + "pick one of the choices on the list.")
        if str(value) in f.disabled:
            raise Unprocessable(where + (f.disabled_note or "that choice needs the publishing API, which is not approved yet."))
        return str(value)
    if f.kind == "multi":
        if not isinstance(value, list) or any(str(v) not in _values(f.options) for v in value):
            raise Unprocessable(where + "tick only choices from the list.")
        if off := [str(v) for v in value if str(v) in f.disabled]:
            raise Unprocessable(where + (f.disabled_note or f"{', '.join(off)} cannot be chosen yet."))
        return [str(v) for v in dict.fromkeys(value)]
    if f.kind == "onoff":
        if not isinstance(value, bool):
            raise Unprocessable(where + "it is on or off.")
        return value
    if f.kind == "text":
        if not isinstance(value, str) or len(value.strip()) > f.max_len:
            raise Unprocessable(where + f"text of at most {f.max_len} characters.")
        return value.strip() or None
    if f.kind == "number":
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise Unprocessable(where + "a whole number.") from None
        if n < 1 or n > 100000:
            raise Unprocessable(where + "a number between 1 and 100000.")
        return n
    if f.kind == "date":
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise Unprocessable(where + "a date like 2026-12-01.")
        try:
            date.fromisoformat(value)
        except ValueError:
            raise Unprocessable(where + "that date does not exist.") from None
        return value
    if f.kind == "person":
        try:
            return str(uuid.UUID(str(value)))
        except ValueError:
            raise Unprocessable(where + "pick a person from the list.") from None
    if f.kind == "people":
        if not isinstance(value, list):
            raise Unprocessable(where + "pick people from the list.")
        try:
            return [str(uuid.UUID(str(v))) for v in dict.fromkeys(value)]
        except ValueError:
            raise Unprocessable(where + "pick people from the list.") from None
    raise Unprocessable(where + "unknown kind of field.")  # pragma: no cover


def check_section(name: str, sent: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """The cleaned values of one section (only the fields sent, merged over what is stored). A field outside the section is refused."""
    fields = {f.key: f for f in SECTIONS[name]}
    out = dict(current or {})
    for key, value in sent.items():
        if key not in fields:
            raise Unprocessable(f"{name}: there is no field called {key!r}.")
        if fields[key].readonly:
            raise Unprocessable(f"{name}: {fields[key].label} is read from {fields[key].source or 'another screen'}: change it there, not here.")
        out[key] = _check_one(fields[key], value)
    return {k: v for k, v in out.items() if v is not None}


def check_steps(steps: Any) -> list[dict[str, Any]]:
    """The channel's step list (a template a new sequence copies). Each step has a name and its own settings; every choice is checked."""
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        raise Unprocessable(f"Steps: a list of at most {MAX_STEPS} steps.")
    out = []
    for n, raw in enumerate(steps, 1):
        if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
            raise Unprocessable(f"Step {n}: give it a name.")
        step: dict[str, Any] = {"name": str(raw["name"]).strip()[:80], "on": bool(raw.get("on", True))}
        for key, options in (("kind", STEP_KINDS), ("who", STEP_WHO), ("agent", STEP_AGENT), ("starts", STEP_STARTS), ("due", STEP_DUE), ("rounds", STEP_ROUNDS), ("resubmitted", STEP_RESUBMIT)):
            if raw.get(key) not in (None, ""):
                if str(raw[key]) not in _values(options):
                    raise Unprocessable(f"Step {n} ({step['name']}): pick one of the choices on the list for {key}.")
                step[key] = str(raw[key])
        if raw.get("person"):
            step["person"] = _check_one(Field("person", f"Step {n} person", "person"), raw["person"])
        if raw.get("tell"):
            step["tell"] = _check_one(Field("tell", f"Step {n} tell when done", "people"), raw["tell"])
        if raw.get("send_back_to") not in (None, ""):
            target = int(raw["send_back_to"]) if str(raw["send_back_to"]).isdigit() else 0
            if not 1 <= target < n:
                raise Unprocessable(f"Step {n} ({step['name']}): a send-back goes to an earlier step.")
            step["send_back_to"] = target
        if raw.get("comment_required") is not None:
            step["comment_required"] = bool(raw["comment_required"])
        out.append(step)
    return out


def fields_for(section: str, type_key: str | None = None) -> tuple[Field, ...]:
    """A section's fields for a channel type: the same everywhere except a project's output goal."""
    if section == "Output goal and schedule" and type_key == PROJECT_TYPE:
        return PROJECT_OUTPUT
    return SECTIONS.get(section, ())


def missing_required(type_sections: tuple[str, ...], setup: dict[str, Any], has_owner: bool, has_approver: bool, type_key: str | None = None) -> list[str]:
    """The required fields still empty, in plain words: a channel can be saved half done, but cannot be made Active until these are filled."""
    gaps = []
    if not has_owner:
        gaps.append("People: Owner or author")
    for name in type_sections:
        for f in fields_for(name, type_key):
            if not f.required:
                continue
            if f.key == "approvers":
                if not has_approver:
                    gaps.append(f"{name}: {f.label}")
                continue
            if f.implied and f.default not in (None, "", []):
                continue  # the page shows this default as picked and Save stores it, so it is not "still to fill in"
            if (setup.get(name) or {}).get(f.key) in (None, "", []):
                gaps.append(f"{name}: {f.label}")
    return gaps


def apply_defaults(section_names: tuple[str, ...], sections: dict[str, dict[str, Any]], type_key: str | None = None) -> dict[str, dict[str, Any]]:
    """Store the defaults the page shows as picked: for every section of the type, a field with an implied default and no value gets it (a dependent field only when its controlling value holds)."""
    out = {k: dict(v) for k, v in sections.items()}
    for name in section_names:
        fields = fields_for(name, type_key)
        if not fields:
            continue
        values = out.setdefault(name, {})
        for f in fields:
            if not f.implied or f.default in (None, "", []) or f.key in values or f.kind in ("person", "people"):
                continue
            if f.when:
                controlling = values.get(f.when)
                held = [str(x).lower() for x in controlling] if isinstance(controlling, list) else [str(controlling).lower()]
                if not any(x in [w.lower() for w in f.when_in] for x in held):
                    continue
            values[f.key] = f.default if not isinstance(f.default, list) else list(f.default)
        if not values:
            out.pop(name)
    return out
