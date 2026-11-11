"""The pre-call brief: what to know before dialling, from the CRM alone (no AI, no network), so it's instant.

Ported from the classic ``app.services.precall_brief``. The persona talking
points and objection handles it used to hard-code are workspace picklists now.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import Integer, String, Text, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.calls.schemas import BriefCampaign, BriefEmail, BriefReply, BriefSignal, CallBrief, Objection
from gtm.modules.calls.vocabulary import ENTITY
from gtm.modules.context import service as context_service
from gtm.modules.mailboxes import privacy
from gtm.platform import picklists
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

_contacts = table(
    "contacts",
    column("id", UUID), column("company_id", UUID), column("persona", String), column("persona_type", String),
    column("outreach_lane", String),
    column("talking_points", JSONB),
)  # fmt: skip
_companies = table(
    "companies", column("id", UUID), column("name", String), column("industry", String), column("employee_count", Integer),
    column("description", Text), column("outbound_summary", Text), column("beacon_angle", Text), column("account_thesis", Text),
)  # fmt: skip
_activities = table(
    "activities",
    column("id", UUID), column("contact_id", UUID), column("type", String), column("source", String), column("content", Text),
    column("email_subject", String), column("created_at"), column("metadata", JSONB), column("medium", String), column("created_by_id", UUID),
    column("email_from", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
)  # fmt: skip
_owners = table("contacts", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
_signals = table(
    "signals",
    column("company_id", UUID), column("signal_type", String), column("title", String), column("summary", Text),
    column("url", String), column("published_at"), column("created_at"),
)  # fmt: skip
_sequences = table(
    "outreach_sequences",
    column("contact_id", UUID), column("subject_1", Text), column("email_1", Text), column("linkedin_message", Text),
    column("created_at"),
)  # fmt: skip

SIGNAL_WINDOW = timedelta(days=120)
# Spec 25.3: the last three from Watchtower, intent and events; older signals fill what's left.
NEW_SIGNALS = 3
MAX_SIGNALS = 5
PERSONA_ALIASES = {"buyer": "economic_buyer", "evaluator": "technical_evaluator"}


def _shorten(text: str | None, limit: int) -> str | None:
    if not text:
        return None
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _event(metadata: Any) -> str:
    # Instantly and the classic log write event_type; the outreach inbox sync writes event.
    return str(metadata.get("event_type") or metadata.get("event") or "").lower() if isinstance(metadata, dict) else ""


async def _owner_view(session: AsyncSession, prospect_id: uuid.UUID) -> privacy.Viewer:
    owners = (await session.execute(select(_owners.c.assigned_to_id, _owners.c.sdr_id).where(_owners.c.id == prospect_id))).first()
    return await privacy.for_record(session, *(owners or (None, None)))


async def _last_email(session: AsyncSession, prospect_id: uuid.UUID) -> BriefEmail | None:
    """The newest outbound email, and whether a later open or click shows it landed."""
    rows = (
        await session.execute(
            select(_activities)
            # Only mail clearly mapped to the account (gtm.modules.mailboxes.privacy).
            .where(_activities.c.contact_id == prospect_id, or_(_activities.c.type == "email", _activities.c.source == "instantly"), privacy.emails_seen(_activities, await _owner_view(session, prospect_id)))
            .order_by(_activities.c.created_at.desc())
            .limit(10)
        )
    ).all()
    # Email history imported from Instantly says "sent".
    sent = next((row for row in rows if _event(row.metadata) in ("", "email_sent", "sent")), None)
    if sent is None:
        return None
    later = {_event(row.metadata) for row in rows if row.created_at > sent.created_at}
    meta = sent.metadata if isinstance(sent.metadata, dict) else {}
    clicked = "email_link_clicked" in later
    return BriefEmail(
        subject=sent.email_subject or meta.get("subject") or "(no subject)",
        sent_at=sent.created_at,
        snippet=_shorten(sent.content or meta.get("body"), 400),
        opened=clicked or "email_opened" in later,
        clicked=clicked,
    )


async def _signals_for(session: AsyncSession, account_id: uuid.UUID | None) -> list[BriefSignal]:
    if account_id is None:
        return []
    rows = (
        await session.execute(
            select(_signals).where(_signals.c.company_id == account_id).order_by(_signals.c.created_at.desc()).limit(10)
        )
    ).all()
    cutoff = utc_now_naive() - SIGNAL_WINDOW
    recent = [row for row in rows if row.created_at and row.created_at >= cutoff][:5] or rows[:5]
    return [
        BriefSignal(type=row.signal_type, title=row.title, summary=_shorten(row.summary, 180), url=row.url, at=row.published_at)
        for row in recent
    ]


def _new_signals(context: dict[str, Any]) -> list[BriefSignal]:
    signals = [BriefSignal(type=row["type"], title=row["detail"], summary=None, url=row["source_url"], at=row["seen_at"]) for row in context["signals"][:NEW_SIGNALS]]
    events = [BriefSignal(type="event", title=" · ".join(str(part) for part in (row["name"], row["role"]) if part), summary=None, url=row["source_url"], at=None) for row in context["events"][:1]]
    return [*signals, *events]


def _campaign(context: dict[str, Any]) -> BriefCampaign:
    touches = context["touches"]
    steps = [touch["step_index"] for touch in touches if touch["step_index"] is not None]
    emails = [touch for touch in touches if touch["channel"] == "email" and touch["direction"] == "out"]
    return BriefCampaign(step=max(steps, default=None), emails_sent=len(emails), last_subject=emails[0]["subject"] if emails else None, linkedin_status=context["contact"]["linkedin_status"])


def _reply(context: dict[str, Any]) -> BriefReply | None:
    if not context["replies"]:
        return None
    latest = context["replies"][0]
    return BriefReply(at=latest["date"], category=latest["category"], summary=latest["summary"] or _shorten(latest["text"], 240))


def _own_points(raw: Any) -> list[str]:
    if isinstance(raw, dict):
        raw = raw.get("points")
    return [str(point).strip() for point in raw if str(point).strip()] if isinstance(raw, list) else []


def _first(account: Any, *fields: str) -> str | None:
    """The first of these account fields with something in it."""
    for field in fields:
        text = (getattr(account, field, None) or "").strip()
        if text:
            return text
    return None


async def build(session: AsyncSession, prospect_id: uuid.UUID) -> CallBrief:
    prospect = (await session.execute(select(_contacts).where(_contacts.c.id == prospect_id))).first()
    if prospect is None:
        raise NotFound("That prospect doesn't exist, or it was deleted.")
    account = None
    if prospect.company_id:
        account = (await session.execute(select(_companies).where(_companies.c.id == prospect.company_id))).first()
    raw_persona = (prospect.persona or prospect.persona_type or "").lower()
    persona = PERSONA_ALIASES.get(raw_persona, raw_persona)

    points = _own_points(prospect.talking_points)
    generic = not points
    if generic:
        options = await picklists.options(session, ENTITY, "talking_point")
        chosen = [o for o in options if o.flags.get(persona)] or [o for o in options if o.flags.get("default")]
        points = [o.label.replace("{account}", account.name if account else "your team") for o in chosen]
    handles = await picklists.options(session, ENTITY, "objection")
    objections = [Objection(objection=o.label, response=o.hint or "") for o in handles if o.flags.get("all") or o.flags.get(persona)]

    sequence = (
        await session.execute(
            select(_sequences).where(_sequences.c.contact_id == prospect_id).order_by(_sequences.c.created_at.desc()).limit(1)
        )
    ).first()
    context = await context_service.for_contact(session, prospect_id, utc_now_naive())
    if context is None:
        raise NotFound("That prospect doesn't exist, or it was deleted.")
    return CallBrief(
        industry=account.industry if account else None,
        employees=account.employee_count if account else None,
        # Read from the account as it stands, nothing generated: what they do, then the angle someone already wrote down (10 Nov 2026).
        account_summary=_shorten(_first(account, "description", "outbound_summary"), 600) if account else None,
        account_angle=_shorten(_first(account, "beacon_angle", "account_thesis"), 600) if account else None,
        outreach_lane=prospect.outreach_lane,
        last_email=await _last_email(session, prospect_id),
        signals=[*_new_signals(context), *await _signals_for(session, prospect.company_id)][:MAX_SIGNALS],
        talking_points=points[:6],
        talking_points_generic=generic,
        objections=objections,
        linkedin_message=sequence.linkedin_message if sequence else None,
        first_email_subject=sequence.subject_1 if sequence else None,
        first_email_snippet=_shorten(sequence.email_1, 400) if sequence else None,
        buying_role=context["contact"]["buying_role"],
        why_this_person=context["contact"]["why_this_person"],
        evidence_url=context["contact"]["evidence_url"],
        campaign=_campaign(context),
        last_reply=_reply(context),
        last_call_summary=next((call["ai_summary"] for call in context["calls"] if call["ai_summary"]), None),
    )
