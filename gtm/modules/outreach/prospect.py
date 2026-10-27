"""One prospect's outreach: sequence enrollment, the AI sequence and its Instantly campaign, engagement, and the stop rule."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, String, Text, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.schemas import AiSequence, AiStep, Engagement, ManualEmail, ProspectOutreach
from gtm.modules.outreach.sequences import prospect_enrollments
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import NotFound

_contacts = table(
    "contacts",
    column("id", UUID), column("company_id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID), column("call_disposition", String),
    column("account_status", String), column("sequence_status", String), column("instantly_status", String),
    column("linkedin_status", String), column("email_open_count", Integer), column("email_last_opened_at"),
    column("enrichment_data", JSONB),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("email_cc_alias", String))
_activities = table(
    "activities", column("contact_id", UUID), column("type", String), column("medium", String), column("call_outcome", String),
    column("created_at"), column("metadata", JSONB),
)  # fmt: skip
_ai = table(
    "outreach_sequences",
    column("id", UUID), column("contact_id", UUID), column("persona", String), column("status", String),
    column("email_1", Text), column("email_2", Text), column("email_3", Text), column("subject_1", Text),
    column("subject_2", Text), column("subject_3", Text), column("linkedin_message", Text),
    column("instantly_campaign_id", String), column("instantly_campaign_status", String), column("generated_at"),
    column("launched_at"), column("created_at"),
)  # fmt: skip
_ai_steps = table(
    "outreach_steps",
    column("id", UUID), column("sequence_id", UUID), column("step_number", Integer), column("subject", Text), column("body", Text),
    column("delay_value", Integer), column("delay_unit", String), column("variants", JSONB), column("status", String),
)  # fmt: skip

# The classic stop rule (app.services.disposition_effects.outreach_stop_reason), which
# every enroll and launch path enforces server-side; mirrored so the page can say why up front.
MEETING_DISPOSITIONS = {"demo_scheduled_booked", "meeting_confirmed"}
STOP_DISPOSITIONS = {"do_not_contact_dnc", "contact_poor_fit", "connected_not_interested"}
MEETING_FUNNEL = {"meeting_booked", "meeting_completed", "closed"}
MEETING_STATUSES = {"meeting_booked", "meeting_done", "in_pipeline"}
LEGACY_DAYS = (0, 3, 7)


def stop_reason(row: Any) -> str | None:
    disposition, status = (row.call_disposition or "").lower(), (row.account_status or "").lower()
    funnel, email, linkedin = (row.sequence_status or "").lower(), (row.instantly_status or "").lower(), (row.linkedin_status or "").lower()
    if disposition == "do_not_contact_dnc" or status == "dnd":
        return "do not contact"
    if "unsubscribed" in (funnel, email):
        return "unsubscribed"
    if "bounced" in (funnel, email):
        return "email bounced"
    if disposition in MEETING_DISPOSITIONS or funnel in MEETING_FUNNEL or status in MEETING_STATUSES or linkedin == "meeting_booked":
        return "meeting booked"
    if disposition in STOP_DISPOSITIONS or "not_interested" in (funnel, status, email) or linkedin == "meeting_rejected":
        return "not interested"
    return None


def zippy_cc(alias: str | None) -> str | None:
    """zippy+acme@beacon.li: CC'd on a rep's own email, it lands on the account."""
    local, _, domain = get_settings().zippy_inbox.strip().partition("@")
    return f"{local}+{alias}@{domain}" if alias and local and domain else None


def _channel(variants: Any) -> str:
    channel = str(variants.get("channel") or "").lower() if isinstance(variants, dict) else ""
    return channel if channel in ("email", "call", "linkedin") else "email"


async def _ai_sequence(session: AsyncSession, prospect_id: uuid.UUID) -> AiSequence | None:
    row = (
        await session.execute(select(_ai).where(_ai.c.contact_id == prospect_id).order_by(_ai.c.created_at.desc()).limit(1))
    ).first()
    if row is None:
        return None
    step_rows = (await session.execute(select(_ai_steps).where(_ai_steps.c.sequence_id == row.id).order_by(_ai_steps.c.step_number))).all()
    steps = [
        AiStep(
            id=s.id, number=s.step_number, channel=_channel(s.variants), subject=s.subject, body=s.body or "",
            delay_value=s.delay_value or 0, delay_unit=s.delay_unit or "Days", status=s.status or "draft",
        )  # fmt: skip
        for s in step_rows
    ]
    if not steps:
        # Drafts from before step rows existed: three emails on days 0, 3 and 7.
        legacy = ((row.subject_1, row.email_1), (row.subject_2, row.email_2), (row.subject_3, row.email_3))
        steps = [
            AiStep(id=None, number=n, channel="email", subject=subject, body=body, delay_value=day, delay_unit="Days", status="draft")
            for n, ((subject, body), day) in enumerate(zip(legacy, LEGACY_DAYS, strict=True), start=1)
            if body
        ]
    return AiSequence(
        id=row.id, status=row.status or "draft", persona=row.persona, generated_at=row.generated_at, launched_at=row.launched_at,
        instantly_campaign_id=row.instantly_campaign_id, instantly_campaign_status=row.instantly_campaign_status,
        linkedin_message=row.linkedin_message, steps=steps,
    )  # fmt: skip


def _manual_email(data: Any) -> ManualEmail | None:
    log = data.get("manual_email") if isinstance(data, dict) else None
    if not isinstance(log, dict):
        return None
    try:
        last_at = datetime.fromisoformat(str(log["last_at"]).replace("Z", "+00:00")) if log.get("last_at") else None
    except ValueError:
        last_at = None
    count = log.get("count")
    return ManualEmail(status=log.get("status"), last_at=last_at, count=count if isinstance(count, int) else 0)


async def _engagement(session: AsyncSession, row: Any) -> Engagement:
    a = _activities
    event = a.c.metadata["event_type"].astext
    counts = (
        await session.execute(
            select(
                # Rows synced before events were tagged count as sends, as the pre-call brief reads them.
                func.count().filter(a.c.type == "email", func.coalesce(event, "email_sent").in_(("email_sent", "manual_email_logged"))),
                func.count().filter(event == "reply_received"),
                func.count().filter(a.c.type == "call"),
                func.count().filter(a.c.type == "call", a.c.call_outcome == "connected"),
                func.count().filter((a.c.type == "linkedin") | (a.c.medium == "linkedin")),
                func.count().filter(a.c.type == "whatsapp"),
                func.max(a.c.created_at).filter(a.c.type.in_(("call", "email", "linkedin", "whatsapp"))),
            ).where(a.c.contact_id == row.id)
        )
    ).one()
    return Engagement(
        emails_sent=counts[0], replies=counts[1], calls=counts[2], connected_calls=counts[3], linkedin_touches=counts[4],
        whatsapp_touches=counts[5], last_touch_at=counts[6], email_opens=row.email_open_count or 0,
        last_opened_at=row.email_last_opened_at,
    )  # fmt: skip


async def prospect_outreach(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID) -> ProspectOutreach:
    row = (await session.execute(select(_contacts).where(_contacts.c.id == prospect_id))).first()
    if row is None:
        raise NotFound("That prospect doesn't exist, or it was deleted.")
    alias = None
    if row.company_id:
        alias = await session.scalar(select(_companies.c.email_cc_alias).where(_companies.c.id == row.company_id))
    enrollments = await prospect_enrollments(session, prospect_id)
    current = next((e for e in enrollments if e.status == "active"), enrollments[0] if enrollments else None)
    return ProspectOutreach(
        enrollment=current,
        past_enrollments=[e for e in enrollments if e is not current],
        ai_sequence=await _ai_sequence(session, prospect_id),
        engagement=await _engagement(session, row),
        manual_email=_manual_email(row.enrichment_data),
        stop_reason=stop_reason(row),
        can_edit=actor.is_admin or actor.user_id in (row.assigned_to_id, row.sdr_id),
        account_cc_address=zippy_cc(alias),
    )
