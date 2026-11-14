"""What counts as a teammate having reached someone, for the "contacted them" blocker on adding people to a sequence.

Only real outreach: an email sent (or a reply to one), a call that connected or left a voicemail, a LinkedIn or WhatsApp message,
a meeting. Not a call that nobody answered, a busy line, a wrong number, an import or a draft (Rakesh, 5 Nov 2026: LabVantage's AE
logged 56 "No Answer" calls in half an hour and each blocked its prospect). It is one definition: change it here. The email, call
and LinkedIn rules follow the classic engine's (app/services/metric_definitions.py), ported as gtm/modules/reports does.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, String, Text, and_, case, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import Select

from gtm.modules.reports.calls import CONNECTED_OUTCOMES, MIN_CONNECTED_SECONDS, NOT_CONNECTED_OUTCOMES, VOICEMAIL_OUTCOMES

_a = table(
    "activities", column("contact_id", UUID), column("created_by_id", UUID), column("created_at"), column("type", String), column("medium", String), column("source", String),
    column("content", Text), column("call_outcome", String), column("call_duration", Integer), column("external_source", String), column("metadata", JSONB),
)  # fmt: skip

SENT_EVENTS = ("email_sent", "manual_email_logged")
# A manual call log starts with the rep's disposition; these are the ones where someone was reached (the classic CONNECTED_DISPOSITION_PREFIXES).
SPOKE_TO_PREFIXES = (
    "demo scheduled/booked", "interested/follow-up required", "meeting confirmed", "gatekeeper (connected to admin, not lead)", "connected - not interested",
    "do not contact/dnc", "contact poor fit", "redirected to other icp", "call back later/rescheduled",
)  # fmt: skip
IMPORTED_HISTORY = "instantly_history"
VERBS = {
    "email": "emailed them", "reply": "had a reply from them", "call": "spoke to them", "voicemail": "left them a voicemail",
    "linkedin": "messaged them on LinkedIn", "whatsapp": "messaged them on WhatsApp", "imessage": "sent them an iMessage", "video_pitch": "sent them a video pitch", "meeting": "met them",
}  # fmt: skip


def _is(channel: str) -> Any:
    return or_(func.lower(_a.c.type) == channel, func.lower(_a.c.medium) == channel)


def kind() -> Any:
    """SQL: what sort of real outreach an activity is (a VERBS key), or NULL when it isn't one."""
    event = func.coalesce(_a.c.metadata["event_type"].astext, "email_sent")
    manual_send = or_(event != "manual_email_logged", func.coalesce(_a.c.metadata["email_status"].astext, "").in_(("", "sent")))
    outcome = func.replace(func.lower(func.trim(func.coalesce(_a.c.call_outcome, ""))), "-", "_")
    content = func.lower(func.trim(func.coalesce(_a.c.content, "")))
    spoke = or_(
        outcome.in_(CONNECTED_OUTCOMES),
        and_(func.lower(_a.c.source) == "manual", or_(*[content.like(f"{prefix}%") for prefix in SPOKE_TO_PREFIXES])),
        and_(outcome.not_in(NOT_CONNECTED_OUTCOMES), func.coalesce(_a.c.call_duration, 0) >= MIN_CONNECTED_SECONDS),
    )  # fmt: skip
    mail = and_(_is("email"), func.coalesce(_a.c.external_source, "") != IMPORTED_HISTORY)
    return case(
        (and_(mail, event == "reply_received"), "reply"),
        (and_(mail, event.in_(SENT_EVENTS), manual_send), "email"),
        (and_(_is("call"), spoke), "call"),
        (and_(_is("call"), outcome.in_(VOICEMAIL_OUTCOMES)), "voicemail"),
        (_is("linkedin"), "linkedin"), (_is("whatsapp"), "whatsapp"), (_is("imessage"), "imessage"), (_is("video_pitch"), "video_pitch"), (_is("meeting"), "meeting"),
        else_=None,
    )  # fmt: skip


def by_others(people: list[uuid.UUID], since: datetime, viewer: uuid.UUID) -> Select:
    """Each person's latest real outreach since then by someone other than the viewer: contact_id, created_by_id, kind, at."""
    sort = kind().label("kind")
    inner = (select(_a.c.contact_id, _a.c.created_by_id, sort, _a.c.created_at)
             .where(_a.c.contact_id.in_(people), _a.c.created_at > since, _a.c.created_by_id.is_not(None), _a.c.created_by_id != viewer).subquery())  # fmt: skip
    return select(inner.c.contact_id, inner.c.created_by_id, inner.c.kind, func.max(inner.c.created_at).label("at")).where(inner.c.kind.is_not(None)).group_by(inner.c.contact_id, inner.c.created_by_id, inner.c.kind)
