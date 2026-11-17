"""What each thing that happens tells the rules. The modules it happens in call these, in their own transactions."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.notifications import service
from gtm.modules.notifications.vocabulary import AUDIT_FINDINGS, CALIBRATION, CONTACTS_THIN, CONTENT_BACKLOG_LOW, HIGH_INTENT, INBOX_PAUSED, INBOX_RESUMED, PRE_EVENT, RESEARCH_READY, RUN_ISSUES, RUN_PROBLEM
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, MOTION_LABELS, OPEN_STATUSES, RESEARCH_SLOT, PARTNER_SLOT, SECTION_LABELS, SECTION_OF
from gtm.platform.config import get_settings
from gtm.platform.identity import UserRecord

CONTACTS_SHOWN = 3
EVIDENCE_SHOWN = 2
RESEARCH_SLOTS = (RESEARCH_SLOT, PARTNER_SLOT)


# The workflows with a webhook, besides research. Each needs someone to hear when it stops.
STOP_NOTIFIED_SLOTS = frozenset({"prospecting", "intent.tracking", "events.participation"})


def crm_url(path: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}{path}"


def _web(value: Any) -> str | None:
    return value if isinstance(value, str) and value.startswith(("http://", "https://")) else None


def _contacts(alert: dict[str, Any]) -> str:
    lines = []
    for item in alert.get("contacts") if isinstance(alert.get("contacts"), list) else []:
        if isinstance(item, dict) and item.get("name"):
            head = ", ".join(str(part) for part in (item.get("name"), item.get("title")) if part)
            lines.append(" · ".join([head, *[str(item[key]) for key in ("phone", "email") if item.get(key)], *([url] if (url := _web(item.get("linkedin_url"))) else [])]))
    return "\n".join(lines[:CONTACTS_SHOWN])


def _evidence(alert: dict[str, Any]) -> str:
    links = []
    for item in alert.get("evidence") if isinstance(alert.get("evidence"), list) else []:
        url = _web(item.get("url") or item.get("source_url")) if isinstance(item, dict) else _web(item)
        if url:
            links.append(url)
    return " · ".join(links[:EVIDENCE_SHOWN])


async def _person(session: AsyncSession, user_id: uuid.UUID | None, role: str) -> dict[str, str] | None:
    """An active teammate. Someone who's left doesn't count as an owner."""
    if user_id is None:
        return None
    user = (await session.execute(select(UserRecord.email, UserRecord.name, UserRecord.is_active).where(UserRecord.id == user_id))).first()
    return {"email": user.email, "name": user.name, "role": role} if user and user.is_active and user.email else None


async def high_intent(session: AsyncSession, alert_id: uuid.UUID, domain: str, deal: DealRecord | None, row: SourcingAccountRecord | None, watch: IntentWatchRecord | None, event: dict[str, Any], alert: dict[str, Any], now: datetime) -> int:
    """A trigger landed (spec 7.4, 10.4 and 10.5)."""
    triggers = event.get("triggers") if isinstance(event.get("triggers"), list) else []
    first = triggers[0] if triggers and isinstance(triggers[0], dict) else {}
    trigger = str(alert.get("title") or first.get("title") or (triggers[0] if triggers and isinstance(triggers[0], str) else "") or "High intent")
    kind = alert.get("kind")
    new_account = alert.get("new_account") if isinstance(alert.get("new_account"), dict) else {}
    ae = await _person(session, deal.assigned_to_id, "ae") if deal else await _person(session, row.assigned_ae_id, "ae") if row else None
    sdr_id = (deal.sdr_id or await session.scalar(select(AccountRecord.sdr_id).where(AccountRecord.id == deal.company_id))) if deal else None
    sdr = await _person(session, sdr_id, "sdr")
    owner = ae or sdr
    stage_id = deal.stage if deal else (row.status if row else None)
    pipeline = await deal_stages.load(session)
    stage = pipeline.label(deal.stage) if deal else "Account Backlog"
    entered = (deal.stage_entered_at or deal.created_at) if deal else (row.backlog_at if row else None)
    company = (deal.name.split(" - ", 1)[0] if deal else (row.company_name if row else (watch.company_name if watch else domain)))
    section = row.section if row else "sales"
    if deal:
        path = f"/deals/{deal.id}"
    else:
        path = "/partner-sourcing?tab=backlog" if section == "partner" else "/sales-sourcing?tab=backlog"
    score, trend = event.get("intent_score"), event.get("trend")
    details: dict[str, Any] = {
        "alert_id": str(alert_id), "deal_id": str(deal.id) if deal else None, "sourcing_account_id": str(row.id) if row else None, "domain": domain, "section": section, "owner": owner, "owner_id": str(deal.assigned_to_id) if deal and deal.assigned_to_id else None, "ae": ae,
        # Both the AE and the SDR hear about it, one notification each (spec 48.6).
        "sdr": sdr if ae else None, "kind": kind, "segment": watch.segment if watch else None,
        "stage_id": stage_id, "motion": row.motion if row else (deal.motion_fit if deal else None), "score": score if isinstance(score, int) else None, "do_not_target": bool(deal and deal.do_not_target), "has_owner_line": True,
        "dedupe": f"{domain}:{first.get('type') or kind or 'trigger'}",
        "tokens": {
            "company": company, "trigger": trigger, "kind": str(kind or "").replace("_", " "), "stage": stage, "days_in_stage": str((now - entered).days) if entered else "0", "score": str(score) if score is not None else "?", "trend": str(trend or "no trend"),
            "why_now": alert.get("why_now"), "past_context": alert.get("past_context"), "contacts": _contacts(alert), "next_step": alert.get("suggested_next_step"), "evidence": _evidence(alert), "url": crm_url(path),
            "person": new_account.get("person"), "new_company": new_account.get("company"), "person_title": new_account.get("title"),
        },
    }  # fmt: skip
    return await service.emit(session, HIGH_INTENT, details, now)


async def run_finished(session: AsyncSession, run: StudioRunRecord, *, failed: bool, now: datetime) -> int:
    """A real research run ended. Test runs set nothing off (spec 8.3)."""
    if run.is_test or run.job_slot not in RESEARCH_SLOTS or not run.motion:
        return 0
    counts = run.counts if isinstance(run.counts, dict) else {}
    qualified = counts.get("qualified_count") if isinstance(counts.get("qualified_count"), int) else None
    motion = MOTION_LABELS.get(run.motion, run.motion)
    section = run.section or SECTION_OF.get(run.motion, "sales")
    base = {"run_id": str(run.id), "motion": run.motion, "section": section}
    log_url = crm_url("/settings/agents")
    fired = await service.emit(session, RUN_PROBLEM, {
        **base, "failed": failed, "qualified": qualified, "dedupe": f"problem:{run.id}",
        "tokens": {"motion": motion, "problem": "failed" if failed else "came up short", "qualified": str(qualified if qualified is not None else 0), "target": str(run.target_qualified or "?"), "error": run.error, "url": log_url},
    }, now)  # fmt: skip
    health = run.health if isinstance(run.health, dict) else {}
    issues = health.get("issues") if isinstance(health.get("issues"), list) else []
    if not failed and health.get("ok") is False and issues:
        lines = [", ".join(f"Round {item[key]}" if key == "round" else str(item[key]) for key in ("round", "step", "type", "source_id") if isinstance(item, dict) and item.get(key) is not None) + (f": {item.get('error')}" if isinstance(item, dict) and item.get("error") else "") for item in issues]
        fired += await service.emit(session, RUN_ISSUES, {
            **base, "dedupe": f"issues:{run.id}",
            "tokens": {"motion": run.motion, "run_id": str(run.id), "issues": "\n".join(lines), "execution_url": "", "url": log_url},
        }, now)  # fmt: skip
    fired += await section_ready(session, section, "The morning's research has finished.", f"ready:{run.id}", now, exclude_run=run.id)
    return fired


async def run_stopped(session: AsyncSession, run: StudioRunRecord, problem: str, now: datetime) -> int:
    """A workflow that didn't start or never answered (spec 29). Research already says so when it ends, and one agent call isn't worth an email."""
    if run.is_test or run.job_slot in RESEARCH_SLOTS or run.job_slot not in STOP_NOTIFIED_SLOTS:
        return 0
    return await service.emit(session, RUN_PROBLEM, {
        "run_id": str(run.id), "motion": run.job_slot, "section": run.section or "sales", "failed": True, "qualified": None, "dedupe": f"stopped:{run.id}",
        "tokens": {"motion": run.job_slot, "problem": problem, "qualified": "0", "target": "0", "error": run.error, "url": crm_url("/settings/agents")},
    }, now)  # fmt: skip


async def slot_unhealthy(session: AsyncSession, slot: str, count: int, error: str | None, run_id: uuid.UUID, key: str, now: datetime) -> int:
    """A Studio job whose last runs all failed (sourcing/slot_health.py). Rides the run-problem rules, so it goes to whoever those tell, research slots included."""
    return await service.emit(session, RUN_PROBLEM, {
        "run_id": str(run_id), "motion": slot, "section": "sales", "failed": True, "qualified": None, "dedupe": key,
        "tokens": {"motion": slot, "problem": f"stopped working: its last {count} runs all failed", "qualified": "0", "target": "0", "error": error, "url": crm_url("/settings/agents")},
    }, now)  # fmt: skip


async def provider_problem(session: AsyncSession, slot: str, problem: str, run_id: uuid.UUID | None, key: str, also_tell: list[str], now: datetime) -> int:
    """A contact provider failed, or MoltSets can't serve a field so Apollo fills it (gtm/modules/enrichment). Rides the run-problem rules, and also tells the people Settings names."""
    return await service.emit(session, RUN_PROBLEM, {
        "run_id": str(run_id) if run_id else None, "motion": slot, "section": "sales", "failed": True, "qualified": None, "dedupe": key, "also_tell": also_tell,
        "tokens": {"motion": slot, "problem": problem, "qualified": "0", "target": "0", "error": None, "url": crm_url("/settings/integrations")},
    }, now)  # fmt: skip


async def waiting_counts(session: AsyncSession, section: str) -> dict[str, int]:
    rows = await session.execute(
        select(SourcingAccountRecord.motion, func.count()).where(SourcingAccountRecord.section == section, SourcingAccountRecord.is_test.is_(False), SourcingAccountRecord.status.in_(OPEN_STATUSES)).group_by(SourcingAccountRecord.motion)
    )
    return dict(rows.tuples().all())


async def section_ready(session: AsyncSession, section: str, why: str, key: str, now: datetime, *, exclude_run: uuid.UUID | None = None) -> int:
    """One email with every motion's counts, once the section's last run is done, so three runs aren't three emails."""
    conditions = [StudioRunRecord.section == section, StudioRunRecord.is_test.is_(False), StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.job_slot.in_(RESEARCH_SLOTS)]
    if exclude_run is not None:
        conditions.append(StudioRunRecord.id != exclude_run)
    if await session.scalar(select(StudioRunRecord.id).where(*conditions).limit(1)):
        return 0
    counts = await waiting_counts(session, section)
    if not sum(counts.values()):
        return 0
    lines = [f"{MOTION_LABELS.get(motion, motion)}: {count} waiting" for motion, count in sorted(counts.items())]
    path = "/partner-sourcing" if section == "partner" else "/sales-sourcing"
    return await service.emit(session, RESEARCH_READY, {
        "section": section, "dedupe": key,
        "tokens": {"section": SECTION_LABELS.get(section, section), "counts": "\n".join(lines), "total": str(sum(counts.values())), "why": why, "url": crm_url(path)},
    }, now)  # fmt: skip


async def pre_event(session: AsyncSession, event_id: uuid.UUID, name: str, days: int, date_text: str, location: str | None, attendees: list[uuid.UUID], lines: list[str], now: datetime) -> int:
    emails = list((await session.scalars(select(UserRecord.email).where(UserRecord.id.in_(attendees), UserRecord.is_active.is_(True)))).all()) if attendees else []
    return await service.emit(session, PRE_EVENT, {
        "attendees": emails, "dedupe": f"{event_id}:{days}",
        "tokens": {"event": name, "days": str(days), "date": date_text, "location": location, "count": str(len(lines)), "companies": "\n".join(lines) or "No watched companies found yet.", "url": crm_url("/settings/events")},
    }, now)  # fmt: skip


async def contacts_thin(session: AsyncSession, section: str, company_id: uuid.UUID, company: str, ready: int, pending: int, missing: list[str], notes: str | None, now: datetime) -> int:
    path = "/partner-sourcing?tab=backlog" if section == "partner" else "/sales-sourcing?tab=backlog"
    return await service.emit(session, CONTACTS_THIN, {
        "section": section, "dedupe": f"thin:{company_id}",
        "tokens": {"company": company, "ready": str(ready), "pending": str(pending), "missing": ", ".join(missing), "notes": notes, "url": crm_url(path)},
    }, now)  # fmt: skip


async def person_of(session: AsyncSession, user_id: uuid.UUID | None) -> dict[str, str] | None:
    return await _person(session, user_id, "ae")


async def inbox_paused(session: AsyncSession, inbox_id: uuid.UUID, email: str, reason: str, rep_id: uuid.UUID, rep: str, now: datetime) -> int:
    return await service.emit(session, INBOX_PAUSED, {
        "owner": await _person(session, rep_id, "ae"), "dedupe": f"inbox-paused:{inbox_id}:{now:%Y-%m-%d-%H}",
        "tokens": {"inbox": email, "reason": reason, "rep": rep, "url": crm_url("/settings/inboxes")},
    }, now)  # fmt: skip


async def inbox_resumed(session: AsyncSession, inbox_id: uuid.UUID, email: str, by: str, rep_id: uuid.UUID, rep: str, now: datetime) -> int:
    return await service.emit(session, INBOX_RESUMED, {
        "owner": await _person(session, rep_id, "ae"), "dedupe": f"inbox-resumed:{inbox_id}:{now:%Y-%m-%d-%H-%M}",
        "tokens": {"inbox": email, "by": by, "rep": rep, "url": crm_url("/settings/inboxes")},
    }, now)  # fmt: skip


async def calibration(session: AsyncSession, person: str, user_id: uuid.UUID, now: datetime) -> int:
    return await service.emit(session, CALIBRATION, {"dedupe": f"{user_id}:{now.isoformat()}", "tokens": {"person": person, "url": crm_url("/settings/agents")}}, now)


# Marketing alerts. Whatever stages a piece, finishes an audit or counts the backlog calls these; the rules are off until an admin switches one on.
async def audit_findings(session: AsyncSession, audit: str, run_id: uuid.UUID, findings: list[str], owner: str | None, now: datetime) -> int:
    if not findings:
        return 0
    return await service.emit(session, AUDIT_FINDINGS, {"dedupe": f"audit:{run_id}", "tokens": {"audit": audit, "count": str(len(findings)), "findings": "\n".join(f"- {line}" for line in findings[:5]), "owner": owner or "nobody yet", "url": crm_url("/marketing")}}, now)


async def content_backlog_low(session: AsyncSession, left: int, days: int, floor: int, now: datetime) -> int:
    return await service.emit(session, CONTENT_BACKLOG_LOW, {"dedupe": f"content-backlog:{now:%G-W%V}", "tokens": {"left": str(left), "days": str(days), "floor": str(floor), "url": crm_url("/marketing")}}, now)
