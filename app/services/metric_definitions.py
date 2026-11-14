"""THE metric dictionary both engines share.

Two metric engines exist for good structural reasons — the performance
scorecard (``app/services/performance_metrics.py``) computes per-rep SQL
aggregates, while SalesAnalytics (``app/api/v1/endpoints/analytics.py``) does
one bulk pass over a window for every rep at once. What they must NEVER do is
disagree on what a metric MEANS. Every definition that both engines need lives
here, and only here:

- what counts as an outbound email / a reply, and WHO sent it (the sender
  mailbox, resolved through users + user_aliases — never created_by_id, which
  Instantly rows do not carry and personal inbox sync sets to the syncing rep),
- the unit a phone call is counted in, and what a CONNECTED call is,
- what a LinkedIn touch is,
- which Meeting rows are the same real-world meeting (cross-source dedupe),
- who a meeting is attributed to,
- what "the meeting happened" means.

The email/call/LinkedIn rules are used by SalesAnalytics, the performance
scorecard, the weekly Team Activity Report and the pod call reports alike.

Attribution note (deliberate, shared): outcome metrics attribute to the deal's
CURRENT ``assigned_to_id`` — reassigning a deal moves its history to the new
owner. Point-in-time ownership would need an ownership-history table that does
not exist yet; both engines share the same rule so at least they agree.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date, datetime, time, timezone as dt_timezone
from typing import Iterable, Literal, Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB

from app.models.activity import Activity
from app.models.deal import Deal
from app.services.zippy_tagging import BEACON_SENDING_DOMAINS, is_zippy_address
from gtm.platform.domains import is_test_prospect

logger = logging.getLogger(__name__)


# ── Workspace timezone ───────────────────────────────────────────────────────


def workspace_zoneinfo(analytics_settings: dict | None) -> ZoneInfo:
    """The workspace's reporting timezone as a ZoneInfo, falling back to UTC.

    ``workspace_timezone`` (analytics settings) decides which calendar day an
    event belongs to on every reporting surface. Storage stays naive UTC —
    only WINDOW BOUNDARIES are computed in this zone and converted back.
    A bad/unknown name falls back to UTC loudly rather than 500ing dashboards.
    """
    name = str((analytics_settings or {}).get("workspace_timezone") or "UTC").strip() or "UTC"
    try:
        return ZoneInfo(name)
    except Exception:
        logger.warning("Unknown workspace_timezone %r — falling back to UTC", name)
        return ZoneInfo("UTC")


def local_midnight_utc(day: date, tz: ZoneInfo) -> datetime:
    """Naive-UTC instant of midnight (00:00) of ``day`` in ``tz`` — the form
    every DB timestamp comparison in this codebase uses."""
    local = datetime.combine(day, time.min, tzinfo=tz)
    return local.astimezone(dt_timezone.utc).replace(tzinfo=None)


def workspace_today(tz: ZoneInfo, now_utc: Optional[datetime] = None) -> date:
    """Today's DATE in the workspace timezone (given a naive-UTC now)."""
    now_utc = now_utc or datetime.utcnow()
    return now_utc.replace(tzinfo=dt_timezone.utc).astimezone(tz).date()


# ── Emails ───────────────────────────────────────────────────────────────────
#
# One Python definition, applied to narrow activity rows by every surface.
# (The scorecard used to count SQL rows by created_by_id: Instantly rows carry
# none, so every rep's Instantly/Replied counts were 0; and personal inbox sync
# stores RECEIVED mail with created_by_id = the syncing rep, so "Manual Email"
# counted inbound mail and the copies CC'd teammates hold.)

# Instantly cold-outreach lookalike domains — unattributed sends on them are
# campaign traffic.
INSTANTLY_DOMAINS = frozenset({"beaconli.co", "beaconli.com", "beaconai.co"})

# Statuses of a manual "Log Email" entry that record a SEND. The dialog also
# logs outcomes ("replied", "no_response", "meeting_booked") of mail sent earlier.
MANUAL_LOG_SEND_STATUSES = frozenset({"", "sent"})

_EMAIL_RE = re.compile(r"[\w.!#$%&'*+/=?^_`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}")
_SUBJECT_PREFIX_RE = re.compile(r"^\s*(?:re|fw|fwd)\s*:\s*", re.IGNORECASE)


def real_deal():
    """SQL: not a training simulation's deal. They're named [TEST] and are nobody's numbers."""
    return ~func.coalesce(Deal.name, "").ilike("[test]%")


# Instantly history the migration brought in. Live sync already holds nearly all of these emails, and the rows keep
# their event under another key, so they stay on the timeline and in Older campaigns and count in nobody's activity.
IMPORTED_HISTORY = "instantly_history"


def email_event_type():
    """The Instantly event type stored in Activity.event_metadata (SQL).

    Rows written before the webhook stamped event_type (and manual UI-logged
    emails) have none — those are sends, hence the 'email_sent' coalesce.
    """
    return func.coalesce(
        func.jsonb_extract_path_text(Activity.event_metadata, "event_type"),
        "email_sent",
    )


def email_activity_filter():
    """SQL prefilter: email rows that can be a send or a reply (not opens,
    clicks, bounces — the bulk of Instantly's rows). Classification itself is
    ``email_event_kind`` in Python."""
    return and_(
        or_(func.lower(Activity.type) == "email", func.lower(Activity.medium) == "email"),
        func.coalesce(Activity.external_source, "") != IMPORTED_HISTORY,
        or_(
            Activity.source == "email_reply",
            email_event_type().in_(("email_sent", "reply_received", "manual_email_logged")),
        ),
    )


def slim_event_metadata():
    """SQL: just the event_metadata keys these definitions read, as a small
    JSON object labelled ``event_metadata``. Aircall and Instantly rows carry
    whole webhook payloads (transcripts, conversation intelligence) in that
    column; aggregating code has no reason to load them."""
    def key(name: str):
        return func.jsonb_extract_path_text(Activity.event_metadata, name)

    return func.jsonb_build_object(
        "event_type", key("event_type"),
        "raw_email_from", key("raw_email_from"),
        "synced_by_user_id", key("synced_by_user_id"),
        "email_status", key("email_status"),
        type_=JSONB,
    ).label("event_metadata")


def email_row_columns() -> tuple:
    """Columns the email definitions need — everything but bodies and payloads."""
    return (
        Activity.id,
        Activity.type,
        Activity.medium,
        Activity.source,
        Activity.external_source,
        Activity.created_by_id,
        Activity.deal_id,
        Activity.contact_id,
        Activity.created_at,
        Activity.email_message_id,
        Activity.email_subject,
        Activity.email_from,
        Activity.email_to,
        Activity.email_cc,
        Activity.email_bcc,
        slim_event_metadata(),
    )


def _metadata(row) -> dict:
    metadata = getattr(row, "event_metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def reported_email_from(row) -> str:
    """Actual sender address, including for rows stored before raw preservation."""
    raw_from = str(_metadata(row).get("raw_email_from") or "").strip()
    if raw_from:
        return raw_from
    return str(getattr(row, "email_from", None) or "").strip()


def email_from_domain(row) -> str:
    from_addr = reported_email_from(row).strip().lower()
    # A test prospect isn't on our domain, whatever the address says.
    return from_addr.split("@", 1)[1] if "@" in from_addr and not is_test_prospect(from_addr) else ""


def zippy_in_cc_or_bcc(row) -> bool:
    """True if any Zippy address appears in email_cc or email_bcc of the row."""
    for field_val in (getattr(row, "email_cc", None), getattr(row, "email_bcc", None)):
        for addr in str(field_val or "").lower().split(","):
            if is_zippy_address(addr):
                return True
    return False


def beacon_sender_local(email_from) -> Optional[str]:
    """Local-part of ``email_from`` when it is one of OUR sending identities,
    else None (received mail or a non-rep sender)."""
    local, _, domain = str(email_from or "").strip().lower().partition("@")
    if not local or not domain or is_test_prospect(email_from):
        return None
    if domain in BEACON_SENDING_DOMAINS or domain.startswith("beaconli."):
        return local
    return None


def beacon_recipient_local(row) -> Optional[str]:
    """Local-part of the first OUR-domain address in email_to/email_cc — the
    rep who RECEIVED this mail (i.e. sent the outreach it replies to)."""
    for field in (getattr(row, "email_to", None), getattr(row, "email_cc", None)):
        for addr in str(field or "").split(","):
            local = beacon_sender_local(addr)
            if local:
                return local
    return None


def email_event_kind(row) -> Optional[Literal["send", "open", "reply"]]:
    """Classify an email Activity: 'send' | 'open' | 'reply' | None.

    Only sends count toward "emails sent"; opens/replies feed open/reply
    rates; other Instantly events (bounce, campaign_completed, lead_*) are
    ignored. A manual "Log Email" entry is a send when it logs one.
    """
    if str(getattr(row, "external_source", None) or "").strip().lower() == IMPORTED_HISTORY:
        return None
    meta = _metadata(row)
    et = str(meta.get("event_type") or "").strip().lower()
    if et == "email_opened":
        return "open"
    if et == "reply_received" or str(getattr(row, "source", None) or "").strip().lower() == "email_reply":
        return "reply"
    if et == "manual_email_logged":
        status = str(meta.get("email_status") or "").strip().lower()
        return "send" if status in MANUAL_LOG_SEND_STATUSES else None
    if et in {"email_sent", ""}:
        return "send"
    return None


def email_out_bucket(row) -> Optional[Literal["manual", "instantly"]]:
    """Emails Out bucket rule, in priority order:

    1. source/external_source says Instantly -> Instantly, whatever the domain.
       Checked FIRST because many Instantly rows have a blank or prospect-domain
       sender; requiring one of our domains before this drops them.
    2. A manual "Log Email" entry (source manual) -> Manual; it has no sender.
    3. Not one of our sending domains -> not an outbound send, do not count.
    4. Positive manual evidence -> Manual, on ANY of our sending domains:
        - source personal_email_sync (rep's own inbox)
        - source gmail_sync (shared Zippy inbox)
        - Zippy in CC/BCC, plain or zippy+<deal-alias> form
    5. Otherwise, the beaconli.com/.co and beaconai.co cold-outreach domains
       default to Instantly; a bare @beacon.li row with no signal is not counted.
    """
    source = str(getattr(row, "source", None) or "").strip().lower()
    external_source = str(getattr(row, "external_source", None) or "").strip().lower()
    if source == "instantly" or external_source.startswith("instantly"):
        return "instantly"
    if source == "manual":
        return "manual"

    domain = email_from_domain(row)
    if domain not in BEACON_SENDING_DOMAINS and not domain.startswith("beaconli."):
        return None
    # Instantly campaigns never CC Zippy and never arrive via a rep's own inbox
    # sync, so either signal means a human send even from a lookalike domain.
    if source in {"personal_email_sync", "gmail_sync"} or zippy_in_cc_or_bcc(row):
        return "manual"
    if domain in INSTANTLY_DOMAINS:
        return "instantly"
    return None


def build_sender_index(users: Iterable, aliases: Iterable) -> dict[str, UUID]:
    """Sending address / local-part -> rep id, from users + user_aliases.

    A rep shares one local-part across our domains (annie@beacon.li ==
    annie@beaconli.com), so the local-part of a primary @beacon.li address maps
    to its user; aliases map by full address (an Instantly mailbox can have a
    different local-part) and claim their local-part only if it is still free.
    ``users`` rows need ``id`` and ``email``; ``aliases`` rows ``user_id``/``email``.
    """
    index: dict[str, UUID] = {}
    for user in users:
        email = str(getattr(user, "email", None) or "").strip().lower()
        if email.endswith("@beacon.li"):
            index[email.split("@")[0]] = user.id
    for alias in aliases:
        email = str(getattr(alias, "email", None) or "").strip().lower()
        if not email or "@" not in email:
            continue
        local, domain = email.split("@", 1)
        if domain in BEACON_SENDING_DOMAINS:
            index[email] = alias.user_id
            index.setdefault(local, alias.user_id)
    return index


def sender_rep_id(address: Optional[str], sender_index: dict[str, UUID]) -> Optional[UUID]:
    """The rep behind one of OUR sending addresses, else None."""
    full = str(address or "").strip().lower()
    local = beacon_sender_local(full)
    if not local:
        return None
    return sender_index.get(full) or sender_index.get(local)


def _syncing_user_id(row) -> Optional[UUID]:
    if getattr(row, "created_by_id", None):
        return row.created_by_id
    raw = _metadata(row).get("synced_by_user_id")
    try:
        return UUID(str(raw)) if raw else None
    except (TypeError, ValueError):
        return None


def email_send_rep_id(row, sender_index: dict[str, UUID]) -> Optional[UUID]:
    """Who SENT this email: the rep whose mailbox is the sender.

    - Manual "Log Email" entries have no sender; the rep who logged it sent it.
    - Personal inbox sync stores everything in the syncing rep's mailbox:
      received mail and copies of teammates' mail they were CC'd on included.
      Such a row is a send only when the syncing user (or one of their
      aliases) is the sender.
    - Everything else (Instantly, the shared Gmail inbox) by sender mailbox.
    """
    source = str(getattr(row, "source", None) or "").strip().lower()
    if source == "manual":
        return getattr(row, "created_by_id", None)
    rep_id = sender_rep_id(reported_email_from(row), sender_index)
    if source == "personal_email_sync" and rep_id != _syncing_user_id(row):
        return None
    return rep_id


def is_outbound_send(row, sender_index: dict[str, UUID]) -> bool:
    """An email one of our people sent: a send event, from one of our sending
    identities (or a manual log), and — for a personal-inbox copy — sent by
    the owner of that inbox. Received mail and CC'd copies are not sends."""
    if email_event_kind(row) != "send" or email_out_bucket(row) is None:
        return False
    if str(getattr(row, "source", None) or "").strip().lower() == "personal_email_sync":
        return email_send_rep_id(row, sender_index) is not None
    return True


def email_reply_rep_id(row, sender_index: dict[str, UUID]) -> Optional[UUID]:
    """The rep a REPLY belongs to — whose outreach earned it — or None when it
    names no rep mailbox (callers then fall back to deal/contact owner).

    The rep's address it was sent TO, else (Instantly reply_received events)
    the rep mailbox stored as email_from, i.e. the account that received it.
    """
    local = beacon_recipient_local(row)
    if local and local in sender_index:
        return sender_index[local]
    return sender_rep_id(reported_email_from(row), sender_index)


def email_addresses(value: Optional[str]) -> list[str]:
    return [match.group(0).lower() for match in _EMAIL_RE.finditer(str(value or ""))]


def normalized_email_subject(value: Optional[str]) -> str:
    subject = str(value or "").strip().lower()
    while True:
        next_subject = _SUBJECT_PREFIX_RE.sub("", subject, count=1)
        if next_subject == subject:
            break
        subject = next_subject.strip()
    return " ".join(subject.split())


def manual_email_dedupe_key(row, rep_key: str) -> Optional[tuple]:
    """Fallback dedupe for legacy manual rows without a message id.

    Distinct Gmail message ids are distinct sends, even when recipient, subject,
    and day match. Collapsing those rows hides legitimate same-thread follow-ups.
    """
    if email_out_bucket(row) != "manual":
        return None
    if str(getattr(row, "email_message_id", None) or "").strip():
        return None
    created_at = getattr(row, "created_at", None)
    if not created_at:
        return None
    recipient_key = None
    contact_id = getattr(row, "contact_id", None)
    if contact_id:
        recipient_key = f"contact:{contact_id}"
    else:
        to_addrs = email_addresses(getattr(row, "email_to", None))
        if to_addrs:
            recipient_key = f"to:{','.join(sorted(set(to_addrs)))}"
    if not recipient_key:
        return None
    subject_key = normalized_email_subject(getattr(row, "email_subject", None)) or "<blank-subject>"
    return ("manual-email", rep_key, created_at.date(), recipient_key, subject_key)


class EmailSendCounter:
    """Counts each send once per rep: one email_message_id is one email, however
    many rows hold it (the sender's inbox sync, the shared Zippy inbox, one row
    per linked deal). Legacy manual rows without an id use
    ``manual_email_dedupe_key``. Feed rows in created_at order."""

    def __init__(self) -> None:
        self._seen_ids: dict[str, set[str]] = defaultdict(set)
        self._seen_manual: dict[str, set[tuple]] = defaultdict(set)

    def count(self, row, rep_key: str) -> Optional[Literal["manual", "instantly"]]:
        """The send's bucket if ``row`` is a new outbound send for ``rep_key``, else None."""
        msg_id = str(getattr(row, "email_message_id", None) or "").strip()
        if msg_id:
            if msg_id in self._seen_ids[rep_key]:
                return None
            self._seen_ids[rep_key].add(msg_id)
        bucket = email_out_bucket(row)
        if bucket is None:
            return None
        manual_key = manual_email_dedupe_key(row, rep_key)
        if manual_key:
            if manual_key in self._seen_manual[rep_key]:
                return None
            self._seen_manual[rep_key].add(manual_key)
        return bucket


# ── Calls ────────────────────────────────────────────────────────────────────


def call_unit():
    """The unit a "call" is counted in: one PHONE CALL, not one activity row.

    An Aircall call emits several rows sharing one call_id (call.created,
    call.answered, call.ended, transcript) — counting rows made one connected
    dial read as 3-4 calls. Manual call logs have no call_id and fall back to
    their own row id, i.e. one row = one call.
    """
    return func.coalesce(Activity.call_id, cast(Activity.id, String))


def call_activity_filter():
    """A call row: type "call" (manual logs, Aircall call events) or medium
    "call" (Aircall transcript/note rows, deduped by ``call_unit``)."""
    return or_(func.lower(Activity.type) == "call", func.lower(Activity.medium) == "call")


# What a CONNECTED call is. SalesAnalytics counted only outcomes
# connected/callback/answered, the scorecard also the manual disposition text,
# the pod report also "talked for a minute": one rep, three numbers.
CONNECTED_CALL_OUTCOMES = frozenset({"connected", "answered", "completed", "success", "callback"})
NOT_CONNECTED_CALL_OUTCOMES = frozenset(
    {"missed", "no_answer", "not_answered", "voicemail", "left_voicemail", "failed", "busy", "attempted"}
)
# Manual call logs start their content with the rep's disposition label. Legacy
# rows kept the UI's default outcome "attempted" whatever the rep picked, so
# the label is what says the call connected.
CONNECTED_DISPOSITION_PREFIXES = (
    "demo scheduled/booked",
    "interested/follow-up required",
    "meeting confirmed",
    "gatekeeper (connected to admin, not lead)",
    "connected - not interested",
    "do not contact/dnc",
    "contact poor fit",
    "redirected to other icp",
    "call back later/rescheduled",
)
# An Aircall call with no recorded outcome counts as connected after a minute.
CONNECTED_CALL_MIN_SECONDS = 60


def _normalized(value) -> str:
    return " ".join(str(value or "").strip().lower().split())


def is_connected_call(row) -> bool:
    """Python form of ``connected_call_filter`` — keep the two in lockstep."""
    outcome = _normalized(getattr(row, "call_outcome", None)).replace("-", "_")
    if outcome in CONNECTED_CALL_OUTCOMES:
        return True
    if _normalized(getattr(row, "source", None)) == "manual" and _normalized(
        getattr(row, "content", None)
    ).startswith(CONNECTED_DISPOSITION_PREFIXES):
        return True
    if outcome in NOT_CONNECTED_CALL_OUTCOMES:
        return False
    return (getattr(row, "call_duration", None) or 0) >= CONNECTED_CALL_MIN_SECONDS


def connected_call_filter():
    """SQL form of ``is_connected_call``."""
    outcome = func.replace(func.lower(func.trim(func.coalesce(Activity.call_outcome, ""))), "-", "_")
    content = func.lower(func.trim(func.coalesce(Activity.content, "")))
    return or_(
        outcome.in_(CONNECTED_CALL_OUTCOMES),
        and_(
            func.lower(Activity.source) == "manual",
            or_(*[content.like(f"{prefix}%") for prefix in CONNECTED_DISPOSITION_PREFIXES]),
        ),
        and_(
            outcome.not_in(NOT_CONNECTED_CALL_OUTCOMES),
            func.coalesce(Activity.call_duration, 0) >= CONNECTED_CALL_MIN_SECONDS,
        ),
    )


# ── LinkedIn ─────────────────────────────────────────────────────────────────


def is_linkedin_touch(row) -> bool:
    """A logged LinkedIn touch. The prospect quick-log writes type="linkedin"
    with no medium, so medium alone missed every one of them."""
    return "linkedin" in (_normalized(getattr(row, "medium", None)), _normalized(getattr(row, "type", None)))


def linkedin_touch_filter(*, include_whatsapp: bool = False):
    channels = ("linkedin", "whatsapp") if include_whatsapp else ("linkedin",)
    return or_(func.lower(Activity.medium).in_(channels), func.lower(Activity.type).in_(channels))


# ── Meetings ─────────────────────────────────────────────────────────────────

# tl;dv and Google Calendar both ingest the SAME real-world meeting as separate
# Meeting rows (different external_source). When both exist we must count it
# once. Prefer tl;dv (only fires on calls that actually happened) over
# google_calendar (can include rescheduled/no-show events) over manual.
MEETING_SOURCE_PRIORITY = {"tldv": 0, "google_calendar": 1, "manual": 2, "": 3}

# Cross-source clock skew: tl;dv stamps `happenedAt` (real start) while Google
# Calendar stamps the scheduled time, so the "same" meeting can differ by a
# minute or two (e.g. 4:30 vs 4:31). Match within this window rather than on an
# exact-minute key, which silently double-counted skewed pairs.
MEETING_DEDUP_TOLERANCE_SECONDS = 5 * 60

# Statuses that EXPLICITLY say the meeting happened. Rarely set by reps — the
# shared inference in `meeting_happened` also treats a past, non-cancelled
# meeting as done, matching what the dashboard has always shown.
HELD_MEETING_STATUSES = frozenset({"held", "completed", "done"})
# Outcomes a rep logs that say it did NOT happen (the rebuilt Meetings page sets
# no_show and rescheduled alongside cancelled).
NOT_HELD_MEETING_STATUSES = frozenset({"cancelled", "no_show", "rescheduled"})


def meeting_happened(row, now: Optional[datetime] = None) -> bool:
    """One definition of "this meeting actually happened".

    Explicit held-ish status wins; otherwise a meeting whose scheduled time has
    passed and that was not cancelled counts as done (reps almost never flip
    the status by hand, so requiring it board-wide undercounted everyone —
    that was the scorecard/dashboard divergence).
    """
    status = str(getattr(row, "status", "") or "").strip().lower()
    if status in HELD_MEETING_STATUSES:
        return True
    if status in NOT_HELD_MEETING_STATUSES:
        return False
    scheduled_at = getattr(row, "scheduled_at", None)
    now = now or datetime.utcnow()
    return scheduled_at is not None and scheduled_at <= now


def meeting_entity_key(row):
    """Entity a meeting belongs to, for cross-source grouping.

    Prefer company_id; fall back to deal_id. Deliberately does NOT use owner —
    tl;dv resolves a rep owner while the Google Calendar row of the SAME meeting
    often has owner=None, so keying on owner splits true duplicates. Nor deal_id
    when a company exists: one source may map the deal and the other only the
    company. Company + time-proximity is the reliable shared signal.
    """
    if row.company_id is not None:
        return ("company", row.company_id)
    if row.deal_id is not None:
        return ("deal", row.deal_id)
    # No company/deal anchor — never cluster these with each other (they share
    # no entity). Key on the row's own id so an unanchored row can only ever be
    # its own singleton group.
    return ("meeting", row.id)


def dedupe_meetings_across_sources(rows) -> list:
    """Collapse cross-source duplicates of the same real meeting to one row.

    Groups by entity (company, falling back to deal) and, within each group,
    clusters rows whose scheduled_at falls within the tolerance window — so a
    tl;dv row and a Google Calendar row a minute apart count once even when
    their owners differ. The tl;dv row wins via `MEETING_SOURCE_PRIORITY`.
    Returns one row per real meeting; order is not guaranteed (callers sort).
    """
    groups: dict[tuple, list] = defaultdict(list)
    for row in rows:
        groups[meeting_entity_key(row)].append(row)

    kept: list = []
    for group in groups.values():
        # Sort by time (None last) so within-tolerance rows sit adjacent.
        group.sort(key=lambda r: (r.scheduled_at is None, r.scheduled_at or datetime.min))
        clusters: list[dict] = []
        for row in group:
            t = row.scheduled_at
            placed = False
            for cluster in clusters:
                anchor = cluster["anchor"]
                if t is not None and anchor is not None:
                    if abs((t - anchor).total_seconds()) <= MEETING_DEDUP_TOLERANCE_SECONDS:
                        cluster["rows"].append(row)
                        placed = True
                        break
                elif t is None and anchor is None:
                    cluster["rows"].append(row)
                    placed = True
                    break
            if not placed:
                clusters.append({"anchor": t, "rows": [row]})
        for cluster in clusters:
            kept.append(
                min(
                    cluster["rows"],
                    key=lambda r: MEETING_SOURCE_PRIORITY.get(
                        str(r.external_source or "").strip().lower(), 99
                    ),
                )
            )
    return kept


def meeting_attendee_rep_ids(row, *, user_ids_by_email: dict[str, UUID]) -> list[UUID]:
    """Reps on the invite. For display only: being invited never gives credit (Rakesh, 14 Nov 2026)."""
    attendees = row.attendees if isinstance(row.attendees, list) else []
    rep_ids: list[UUID] = []
    seen: set[UUID] = set()
    for attendee in attendees:
        if not isinstance(attendee, dict):
            continue
        email = str(attendee.get("email") or "").strip().lower()
        rep_id = user_ids_by_email.get(email)
        if rep_id and rep_id not in seen:
            seen.add(rep_id)
            rep_ids.append(rep_id)
    return rep_ids


async def credited_ae_by_meeting(session, rows) -> dict[UUID, UUID | None]:
    """meeting id -> the AE it counts for: the deal's AE, else the account's AE, else None (gtm.platform.ownership)."""
    from app.models.company import Company
    from gtm.platform.ownership import credited_ae

    rows = list(rows)
    deal_ids = {row.deal_id for row in rows if row.deal_id}
    deals = {d.id: (d.assigned_to_id, d.company_id) for d in (await session.execute(select(Deal.id, Deal.assigned_to_id, Deal.company_id).where(Deal.id.in_(deal_ids)))).all()} if deal_ids else {}
    company_ids = {row.company_id or (deals.get(row.deal_id) or (None, None))[1] for row in rows} - {None}
    accounts = dict((await session.execute(select(Company.id, Company.assigned_to_id).where(Company.id.in_(company_ids)))).all()) if company_ids else {}
    return {
        row.id: credited_ae((deals.get(row.deal_id) or (None, None))[0], accounts.get(row.company_id or (deals.get(row.deal_id) or (None, None))[1]))
        for row in rows
    }


def meeting_rep_ids(row, *, credited: dict[UUID, UUID | None]) -> list[UUID | None]:
    """Who a meeting counts for: only its credited AE (``credited_ae_by_meeting``). [None] = Unassigned."""
    return [credited.get(row.id)]
