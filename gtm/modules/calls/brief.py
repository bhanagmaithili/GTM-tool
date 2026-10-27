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

from gtm.modules.calls.schemas import BriefEmail, BriefSignal, CallBrief, Objection
from gtm.modules.calls.vocabulary import ENTITY
from gtm.platform import picklists
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

_contacts = table(
    "contacts",
    column("id", UUID), column("company_id", UUID), column("persona", String), column("persona_type", String),
    column("outreach_lane", String),
    column("talking_points", JSONB),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("name", String), column("industry", String), column("employee_count", Integer))
_activities = table(
    "activities",
    column("id", UUID), column("contact_id", UUID), column("type", String), column("source", String), column("content", Text),
    column("email_subject", String), column("created_at"), column("metadata", JSONB),
)  # fmt: skip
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
PERSONA_ALIASES = {"buyer": "economic_buyer", "evaluator": "technical_evaluator"}


def _shorten(text: str | None, limit: int) -> str | None:
    if not text:
        return None
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _event(metadata: Any) -> str:
    return str(metadata.get("event_type") or "").lower() if isinstance(metadata, dict) else ""


async def _last_email(session: AsyncSession, prospect_id: uuid.UUID) -> BriefEmail | None:
    """The newest outbound email, and whether a later open or click shows it landed."""
    rows = (
        await session.execute(
            select(_activities)
            .where(_activities.c.contact_id == prospect_id, or_(_activities.c.type == "email", _activities.c.source == "instantly"))
            .order_by(_activities.c.created_at.desc())
            .limit(10)
        )
    ).all()
    sent = next((row for row in rows if _event(row.metadata) in ("", "email_sent")), None)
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


def _own_points(raw: Any) -> list[str]:
    if isinstance(raw, dict):
        raw = raw.get("points")
    return [str(point).strip() for point in raw if str(point).strip()] if isinstance(raw, list) else []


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
    return CallBrief(
        industry=account.industry if account else None,
        employees=account.employee_count if account else None,
        outreach_lane=prospect.outreach_lane,
        last_email=await _last_email(session, prospect_id),
        signals=await _signals_for(session, prospect.company_id),
        talking_points=points[:6],
        talking_points_generic=generic,
        objections=objections,
        linkedin_message=sequence.linkedin_message if sequence else None,
        first_email_subject=sequence.subject_1 if sequence else None,
        first_email_snippet=_shorten(sequence.email_1, 400) if sequence else None,
    )
