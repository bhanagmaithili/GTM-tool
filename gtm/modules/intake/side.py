"""Sales or Partnership on a marketing lead (R24 part B, 15 Nov 2026): the qualifier's side and motion, a person's move, the partner route and the 24-hour alert.

Everything here is behind OFF switches (lead_automation.partner_route_on and partner_alert_on) and sends nothing by itself. A missing, invalid or
contradictory answer is "unclear" and never an error: the lead stays visible and a person decides. A partnership or unclear lead is never marked
Not a fit by a machine. A partner lead never gets a sales owner: its company gets a Partnerships row (company_workspace) and nothing else.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.accounts.models import AccountRecord, SourcingBatch
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.intake import activity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.models import LeadAutomationRecord
from gtm.modules.notifications import audience
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationSettingsRecord
from gtm.modules.sourcing.models import SourcingSettingsRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
SIDES = ("sales", "partnership", "unclear")
SALES_MOTIONS = ("M1", "M2", "M4")
PARTNER_MOTIONS = ("M3", "M5")
FITS = ("strong", "possible", "weak")
DEFAULT_MOTION = {"sales": "M1", "partnership": "M3"}
SIDE_LABEL = {"sales": "Sales", "partnership": "Partnership", "unclear": "Unclear"}
PARTNER_SPACE = "partner_leads"  # the first post: a partnership lead arrived
ALERT_SPACE = "partnership_leads"  # the 24-hour alert
LATE_AFTER = timedelta(hours=24)
AGENT = "Lead automation"


def _text(value: Any) -> str | None:
    return " ".join(value.split()) or None if isinstance(value, str) else None


def _flag(value: Any) -> bool:
    return value is True or (isinstance(value, str) and value.strip().lower() in ("true", "yes", "1"))


def parse(item: dict[str, Any] | None) -> dict[str, Any] | None:
    """The qualifier's side answer, read tolerantly. None when it gave none of the fields (the lead keeps its side, null).

    Anything invalid or contradictory (a side with no motion valid for it, a motion that doesn't match the side, an unknown side) is "unclear".
    """
    if not isinstance(item, dict) or not any(item.get(key) not in (None, "") for key in ("side", "motion", "also_partner")):
        return None
    side = (_text(item.get("side")) or "").lower()
    motion = (_text(item.get("motion")) or "").upper() or None
    if motion not in SALES_MOTIONS + PARTNER_MOTIONS:
        motion = None  # outside M1-M5 (Studio saw "Out"): read as no motion; the side stays and a person or the default fills it
    if side == "sales" and motion is None:  # a partnership with no motion stays "unclear": M3 or M5 is a person's call
        pass
    elif side == "sales" and motion in SALES_MOTIONS or side == "partnership" and motion in PARTNER_MOTIONS:
        pass
    else:
        side, motion = "unclear", None
    fit = (_text(item.get("partner_fit")) or "").lower()
    return {
        "side": side, "motion": motion, "also_partner": side == "sales" and _flag(item.get("also_partner")),
        "side_reason": _text(item.get("side_reason")), "partner_fit": fit if side == "partnership" and fit in FITS else None,
        "partner_fit_reason": _text(item.get("partner_fit_reason")) if side == "partnership" else None,
    }  # fmt: skip


def importance_of(item: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """The qualifier's importance and why, read tolerantly: A/B/C in any case; any other word is kept as text (shortened); missing = None. Never an error."""
    if not isinstance(item, dict):
        return None, None
    value = _text(item.get("importance"))
    return ((value[:16].upper() if len(value) == 1 else value[:16]) if value else None), _text(item.get("importance_reason"))


async def store_importance(session: AsyncSession, lead: Lead, item: dict[str, Any] | None) -> None:
    """Keep the qualifier's importance and why on the lead, in a savepoint: a failure here never blocks the lead. Not said = left as it was."""
    value, why = importance_of(item)
    if value is None:
        return
    try:
        async with session.begin_nested():
            lead.importance, lead.importance_reason = value, why
    except Exception:  # noqa: BLE001
        log.warning("importance not stored for lead %s", lead.id)


def importance_order() -> list[Any]:
    """Most important first: A, B, C, then any other word, then none."""
    return [case((func.upper(Lead.importance) == "A", 1), (func.upper(Lead.importance) == "B", 2), (func.upper(Lead.importance) == "C", 3), (Lead.importance.is_not(None), 4), else_=5)]


def importance_line(lead: Lead) -> str:
    """" Importance B: why." for a chat post, or nothing."""
    return f" Importance {lead.importance}{': ' + lead.importance_reason if lead.importance_reason else ''}." if lead.importance else ""


def headline(verdict: str, answer: dict[str, Any], reason: str | None) -> str:
    """The history line for a qualified lead: "Qualified: Target, Partnership, M3: why". A partnership lead never leads with the customer verdict."""
    why = answer.get("side_reason") or reason
    if answer["side"] == "partnership":
        parts = ["Partnership", answer["motion"], f"partner fit: {answer['partner_fit']}" if answer.get("partner_fit") else None]
        return "Qualified: " + ", ".join(p for p in parts if p) + (f": {why}" if why else ".")
    parts = [verdict, SIDE_LABEL[answer["side"]], answer["motion"]]
    return "Qualified: " + ", ".join(p for p in parts if p) + (f": {why}" if why else ".")


def is_partner_fit(lead: Lead, verdict: str | None, answer: dict[str, Any]) -> bool:
    """A partnership lead is a fit for the partner route when its partner fit is strong or possible (a weak or missing one waits for a person)."""
    return answer["side"] == "partnership" and answer.get("partner_fit") in ("strong", "possible")


async def apply_answer(session: AsyncSession, lead: Lead, answer: dict[str, Any], verdict: str, reason: str | None, run_id: str | None = None) -> bool:
    """Store the qualifier's side on the lead and write its history lines, in a savepoint: a failure here never blocks the lead. A person's own choice is never overwritten."""
    if lead.side_set_by_id is not None:
        return False
    try:
        async with session.begin_nested():
            lead.side, lead.motion, lead.also_partner, lead.partner_fit = answer["side"], answer["motion"], answer["also_partner"], answer["partner_fit"]
            activity.add(session, lead.id, "side_set", headline(verdict, answer, reason), agent="Qualification agent",
                         detail={"side": answer["side"], "motion": answer["motion"], "also_partner": answer["also_partner"], "partner_fit": answer["partner_fit"],
                                 "side_reason": answer["side_reason"], "partner_fit_reason": answer["partner_fit_reason"], "verdict": verdict, "run_id": run_id})  # fmt: skip
            if answer["also_partner"]:
                activity.add(session, lead.id, "side_set", "Could also be a partner: it goes to Sales with a flag, and a person can move it across on purpose.", agent="Qualification agent", detail={"also_partner": True})
            await session.flush()
        return True
    except Exception:  # noqa: BLE001
        log.exception("lead %s: the side was not stored", lead.id)
        return False


async def set_by_person(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, side: str, motion: str | None) -> Lead:
    """A person puts the lead on a side (and motion) until it is accepted. Every move is in its history."""
    lead = await session.get(Lead, lead_id, with_for_update=True)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    if lead.status != "pending":
        raise Unprocessable("A lead's side can be changed only until it is accepted.")
    if side not in SIDES:
        raise Unprocessable("A lead is Sales, Partnership or Unclear.")
    if side == "unclear":
        motion = None
    else:
        motion = (motion or DEFAULT_MOTION[side]).upper()
        allowed = SALES_MOTIONS if side == "sales" else PARTNER_MOTIONS
        if motion not in allowed:
            raise Unprocessable(f"A {SIDE_LABEL[side]} lead takes {', '.join(allowed)}.")
    before = (lead.side, lead.motion)
    lead.side, lead.motion, lead.side_set_by_id = side, motion, actor.user_id
    if side != "sales":
        lead.also_partner = False
    if side != "partnership":
        lead.partner_fit = None
    old = SIDE_LABEL.get(before[0] or "sales")
    said = f"Moved to {SIDE_LABEL[side]}{', ' + motion if motion else ''} by {actor.name}" if (before[0] or "sales") != side else f"Set to {SIDE_LABEL[side]}{', ' + motion if motion else ''} by {actor.name}"
    activity.add(session, lead.id, "side_set", said + (f" (was {old}{', ' + before[1] if before[1] else ''})" if before[0] else "") + ".", actor_id=actor.user_id,
                 detail={"side": side, "motion": motion, "from_side": before[0], "from_motion": before[1]})  # fmt: skip
    await session.commit()
    return lead


# ---- the partner route -------------------------------------------------------------------------------------------------------------------------


async def partner_sdr(session: AsyncSession) -> UserRecord | None:
    settings = await session.get(SourcingSettingsRecord, 1)
    person = await session.get(UserRecord, settings.partner_default_sdr_id) if settings and settings.partner_default_sdr_id else None
    return person if person is not None and person.is_active else None


async def route_partner(session: AsyncSession, lead: Lead, cfg: LeadAutomationRecord, now: datetime, *, by: uuid.UUID | None = None) -> str:
    """A fit partnership lead goes to the partner SDR in Sourcing settings: no rotation, no territory. "waiting" (switch off), "nobody" (no one set), "assigned"."""
    if not cfg.partner_route_on:
        return "waiting"  # a partnership lead never goes through the Sales rotation: a person takes it
    person = await partner_sdr(session)
    if person is None:
        activity.add(session, lead.id, "assigned", "Nobody is set as the partner SDR in Sourcing settings, so this partnership lead waits for a person.", agent=AGENT, detail={"partner": True, "assigned": False})
        return "nobody"
    lead.status, lead.assigned_to_id, lead.routing_reason, lead.decided_by_id, lead.decided_at = "marketing_lead", person.id, "partner_default", by, now
    activity.add(session, lead.id, "assigned", f"Accepted as a partnership lead and given to {person.name}, the partner SDR in Sourcing settings.", agent=AGENT, actor_id=by,
                 detail={"partner": True, "assigned_to": str(person.id)})  # fmt: skip
    for step in (lambda: accept_partner(session, lead, person.id, None, now), lambda: chat_post(session, lead, person, cfg, now)):
        try:
            async with session.begin_nested():
                await step()
        except Exception as error:  # noqa: BLE001
            activity.add(session, lead.id, "research_started", f"A follow-up step failed and was skipped: {str(error)[:200]}", agent=AGENT)
    return "assigned"


async def accept_partner(session: AsyncSession, lead: Lead, sdr_id: uuid.UUID | None, actor_id: uuid.UUID | None, now: datetime) -> str:
    """The partner side only: the company (made if new) with a Partnerships row, motion from the lead, status new, SDR = the assignee, and a partner
    prospect for the person. Never a sales owner or sales SDR, and no Sales sourcing row. A person's accept (actor_id) records the motion as theirs."""
    from gtm.modules.accounts import motion as account_motion

    if lead.is_test:  # test data never reaches Partnerships: no company, no Partnerships row, no partner prospect
        activity.add(session, lead.id, "research_started", "A test lead: no partner account or Partnerships row was made.", agent=AGENT, actor_id=actor_id)
        return "test"
    domain = (lead.domain or "").strip().lower()
    if not domain:
        activity.add(session, lead.id, "research_started", "No company web address on the lead, so no partner account was made.", agent=AGENT, actor_id=actor_id)
        return "no_domain"
    company = await session.scalar(select(AccountRecord).where(AccountRecord.domain == domain, AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None)).limit(1))
    created = company is None
    if company is None:
        batch = SourcingBatch(filename="Marketing lead (partnership)", status="completed", total_rows=1, processed_rows=1, created_companies=1, meta={"source": "marketing_lead", "lead_id": str(lead.id)},
                              created_by_id=actor_id, created_by_name="Marketing lead", created_at=now, updated_at=now)  # fmt: skip
        session.add(batch)
        await session.flush()
        company = AccountRecord(id=uuid.uuid4(), name=lead.company_name or domain, domain=domain, sourcing_batch_id=batch.id, created_by_id=actor_id, created_by_name="Marketing lead", enrichment_sources={}, events=[], use_case=[], created_at=now, updated_at=now)
        session.add(company)
        await session.flush()
    row = await session.scalar(select(W).where(W.company_id == company.id, W.workspace == workspace.PARTNER).with_for_update())
    if row is None:
        row = W(id=uuid.uuid4(), company_id=company.id, workspace=workspace.PARTNER, status="new", source="marketing_lead", sdr_id=sdr_id, partner_types=[], platforms=[], created_by_id=actor_id, created_at=now, updated_at=now)
        session.add(row)
        await session.flush()
    elif row.sdr_id is None and sdr_id:
        row.sdr_id, row.updated_at = sdr_id, now
    if lead.motion:
        await account_motion.set_motion(session, company, workspace.PARTNER, lead.motion, actor_id, "A marketing lead was accepted as a partnership lead.", machine=actor_id is None, now=now)
    lead.account_id = lead.account_id or company.id
    await _partner_prospect(session, lead, company.id, sdr_id, now)
    activity.add(session, lead.id, "research_started", f"{'Made' if created else 'Found'} {company.name} and gave it a Partnerships row ({lead.motion or 'no motion'}, status new); no Sales owner or Sales sourcing row.",
                 agent=AGENT, actor_id=actor_id, detail={"account_id": str(company.id), "workspace": workspace.PARTNER})  # fmt: skip
    return "added" if created else "attached"


async def _partner_prospect(session: AsyncSession, lead: Lead, company_id: uuid.UUID, sdr_id: uuid.UUID | None, now: datetime) -> None:
    from sqlalchemy import func

    from gtm.modules.prospects.models import ProspectRecord
    from gtm.modules.prospects.persona import classify_persona

    email = (lead.email or "").lower() or None
    if not email or not (lead.first_name or lead.last_name):
        return
    found = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email).limit(1))
    if lead.prospect_id is not None:
        return
    if found is not None:
        lead.prospect_id = found.id
        return
    person = ProspectRecord(id=uuid.uuid4(), company_id=company_id, first_name=lead.first_name or "", last_name=lead.last_name, title=lead.title, email=email, phone=lead.phone, events=[], email_open_count=0, email_click_count=0,
                            sdr_id=sdr_id, enrichment_data={"source": "marketing_lead", "lead_id": str(lead.id)}, created_at=now, updated_at=now, version=1)  # fmt: skip
    person.persona = classify_persona(person.title, person.seniority)
    session.add(person)
    await session.flush()
    lead.prospect_id = person.id


async def _post(session: AsyncSession, space_key: str, lead: Lead, text: str, now: datetime, kind: str, label: str, who: str, *, rule: str, side: str | None = None) -> str:
    """One post to a chat space. `rule` is the starting rule in Settings → Notifications that says where it goes (and can switch it off); `space_key` is where it has always gone, used when that choice is missing, off or has no webhook."""
    from gtm.modules.intake import follow_up
    from gtm.modules.notifications import service as notification_service

    if lead.is_test and space_key != follow_up.SPACE_KEY:  # test data never reaches Partnerships or its chat; only the Marketing leads space gets a [TEST] post
        activity.add(session, lead.id, kind, f"[TEST] A test lead: nothing was posted to the {label} chat.", agent=AGENT, detail={"ok": None, "test": True}, at=now.replace(tzinfo=UTC))
        return "test"
    space, on = await notification_service.post_space(session, rule, side, space_key)
    if not on:
        return "off"
    if notification_settings.can_post(space) is not None:
        return "no_space"
    url = notification_settings.webhook_of(space)
    if not url or not google_chat.allowed_here(url):
        return "not_allowed"
    sent = f"[TEST] {text}" if lead.is_test else text
    try:
        await google_chat.post(url, sent)
    except Exception as error:  # a chat problem never undoes anything
        log.warning("%s chat post failed: %s", label, error)
        activity.add(session, lead.id, kind, f"The {label} chat post failed: {str(error)[:200]}", agent=AGENT, detail={"ok": False}, at=now.replace(tzinfo=UTC))
        return "failed"
    activity.add(session, lead.id, kind, f"Posted to the {label} chat, tagging {who}. It said: {sent}", agent=AGENT, detail={"ok": True, "text": sent}, at=now.replace(tzinfo=UTC))
    return "posted"


def _who(lead: Lead) -> str:
    name = " ".join(filter(None, [lead.first_name, lead.last_name])) or lead.email or "A lead"
    company = lead.company_name or lead.domain
    return f"{name}{f' ({company})' if company else ''}"


async def chat_post(session: AsyncSession, lead: Lead, person: UserRecord, cfg: LeadAutomationRecord, now: datetime) -> str:
    """"Partnership lead received, assigned to <person>" in the Partner Leads space, tagging them. Needs chat_post_on and the space set and on."""
    if not cfg.chat_post_on:
        return "off"
    settings = await session.scalar(select(NotificationSettingsRecord).limit(1))
    who = audience.mention_or_name(person.email, person.name, settings)  # a real tag only with their numeric Chat ID, else their name in plain words
    return await _post(session, PARTNER_SPACE, lead, f"Partnership lead received: {_who(lead)}{', ' + lead.motion if lead.motion else ''}, assigned to {who}.{importance_line(lead)}", now, "chat_posted", "Partner Leads", person.name, rule="partner_lead_received")


# ---- the 24-hour alert -------------------------------------------------------------------------------------------------------------------------


def acted_on(lead: Lead, events: list[Event]) -> bool:
    """Someone has dealt with it: a person left it Pending (accepted, Not a fit, Duplicate), or a person did anything to it (moved its side, saved a change).
    Opening it doesn't count. A machine's assignment isn't a person acting."""
    if lead.status not in ("pending", "marketing_lead") and lead.decided_by_id is not None:
        return True
    return any(e.actor_id is not None and e.kind != "arrived" for e in events)


def is_late(lead: Lead, events: list[Event], now: datetime) -> bool:
    return lead.side == "partnership" and not lead.is_test and lead.status in ("pending", "marketing_lead") and now.replace(tzinfo=UTC) - lead.received_at.astimezone(UTC) >= LATE_AFTER and not acted_on(lead, events)


async def late_tags(session: AsyncSession, space: ChatSpaceRecord) -> list[str]:
    """Who the alert tags: the space's own "late alert" emails, else the partner SDR and the partner reviewers in Notifications settings."""
    settings = await session.scalar(select(NotificationSettingsRecord).limit(1))
    emails = notification_settings.clean_emails(space.late_alert_emails)
    if not emails:
        sdr = await partner_sdr(session)
        emails = notification_settings.clean_emails(([sdr.email] if sdr and sdr.email else []) + list(settings.partner_reviewers or [] if settings else []))
    return [audience.mention(email, settings) for email in emails] if settings is not None else emails


async def late_alert(session: AsyncSession, now: datetime, cfg: LeadAutomationRecord, *, batch: int = 20) -> int:
    """One message per partnership lead nobody has acted on in 24 hours, tagging the people the space names. Once per lead (its history says late_alert). Nothing posts until the space is set."""
    if not cfg.partner_alert_on:
        return 0
    from gtm.modules.notifications import service as notification_service

    space, on = await notification_service.post_space(session, "partner_lead_late_24h", None, ALERT_SPACE)
    if not on or notification_settings.can_post(space) is not None or space is None:
        return 0
    url = notification_settings.webhook_of(space)
    if not url or not google_chat.allowed_here(url):
        return 0
    already = select(Event.lead_id).where(Event.kind == "late_alert")
    cutoff = now.replace(tzinfo=UTC) - LATE_AFTER
    leads = (await session.scalars(select(Lead).where(Lead.side == "partnership", Lead.is_test.is_(False), Lead.status.in_(("pending", "marketing_lead")), Lead.received_at <= cutoff, Lead.id.not_in(already)).order_by(Lead.received_at).limit(batch * 3).with_for_update(skip_locked=True))).all()
    from gtm.modules.intake.automation import events_of

    events = await events_of(session, [lead.id for lead in leads])
    tags = await late_tags(session, space)
    sent = 0
    for lead in leads:
        if sent == batch or not is_late(lead, events[lead.id], now):
            continue
        text = f"Late: no one has acted on the partnership lead {_who(lead)} in 24 hours. {' '.join(tags)}".strip()
        try:
            await google_chat.post(url, text)
            ok = True
        except Exception as error:  # noqa: BLE001
            log.warning("late alert failed: %s", error)
            ok = False
        activity.add(session, lead.id, "late_alert", "Posted the 24-hour alert to the Partnership leads chat." if ok else "The 24-hour alert to the Partnership leads chat failed and will not be repeated.", agent=AGENT, detail={"ok": ok}, at=now.replace(tzinfo=UTC))
        sent += 1
    await session.commit()
    return sent
