"""Two Studio jobs for an event's accounts, both seeded OFF (plan section 4): ``events.fit_score`` and ``events.not_attending_rank``.

The CRM sends what it knows, Studio answers, and the CRM keeps the answer: the fit summary in ``event_fit``, the ranked companies that are not going as
rows of ``event_accounts`` with ``attending`` false. Neither job sends anything to anyone; a person reads the answer and decides.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, true
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_models import EventAccountRecord, EventFitRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.prospects.vocabulary import PERSONAS
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, MOTION_LABELS
from gtm.platform import workspace
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

FIT_SLOT, RANK_SLOT = "events.fit_score", "events.not_attending_rank"
SLOTS = (FIT_SLOT, RANK_SLOT)
CANDIDATES = 200
CRM_STATUS = {v.NEW: "none", v.PROSPECTED: "prospecting", v.ACTIVE_DEAL: "active_deal", v.CUSTOMER: "customer"}


async def queue(session: AsyncSession, event: EventRecord, slot_key: str, now: datetime, *, started_by: uuid.UUID | None = None, extra: dict[str, Any] | None = None) -> StudioRunRecord:
    """Put a run in line for the tick. The slot is off until an admin sets it up, and then this says so rather than starting anything. The caller commits."""
    slot = await session.get(StudioJobSlotRecord, slot_key)
    if slot is None or not slot.ready:
        raise Conflict(f"The {slot_key} slot is switched off or has no agent ID yet (Settings → Agents & Workflows).")
    busy = await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == slot_key, StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["event_id"].astext == str(event.id)).limit(1))
    if busy is not None:
        raise Conflict("That is already running for this event.")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=slot_key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[], request={"event_id": str(event.id), **(extra or {})})
    session.add(run)
    await session.flush()
    return run


def _event_of(run: StudioRunRecord) -> uuid.UUID:
    return uuid.UUID(str((run.request or {}).get("event_id")))


def _event_view(event: EventRecord) -> dict[str, Any]:
    return {"id": str(event.id), "name": event.name, "date_start": event.date_start.isoformat() if event.date_start else None, "date_end": event.date_end.isoformat() if event.date_end else None, "location": event.location, "edition_year": event.edition_year}


async def build_fit(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    event = await session.get(EventRecord, _event_of(run))
    if event is None:
        raise StudioError("That event was deleted before its scoring started.")
    rows = (await session.execute(
        select(EventParticipationRecord, AccountRecord.domain).join(AccountRecord, AccountRecord.id == EventParticipationRecord.company_id)
        .where(EventParticipationRecord.event_id == event.id, EventParticipationRecord.confirmed.is_(True), EventParticipationRecord.rejected.is_(False))
    )).all()  # fmt: skip
    states = await match.states_of(session, [p.company_id for p, _ in rows])
    participants = [
        {"company_id": str(p.company_id), "domain": domain, "role": p.role, "edition_year": p.edition_year, "titles": [x["title"] for x in (p.people or []) if x.get("title")] or ([p.title] if p.title else [])}
        for p, domain in rows
    ]  # fmt: skip
    status = {str(cid): CRM_STATUS[s.group] for cid, s in states.items()}
    data = {"event": _event_view(event), "participants": participants, "motions": {code: MOTION_LABELS[code] for code in ("M1", "M2", "M3", "M4", "M5")}, "personas": [o.value for o in PERSONAS], "crm_status": status}
    return {"data": json.dumps(data), "event_id": str(event.id)}


def _persona_text(value: Any) -> str | None:
    """Persona match as text: a word or \"true\"/\"false\"; a JSON boolean from the agent is kept as that text, not dropped."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value[:40] or None if isinstance(value, str) else None


async def finish_fit(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Keep the summary and the per-account answers, once, and tag each participation with the motion and persona Studio named."""
    if output and run.ingested_at is None:
        event_id = _event_of(run)
        if await session.get(EventRecord, event_id) is not None:
            accounts = [a for a in (output.get("accounts") or []) if isinstance(a, dict)]
            summary = output.get("summary") if isinstance(output.get("summary"), dict) else {}
            ws = workspace.current(session)
            row = await session.scalar(select(EventFitRecord).where(EventFitRecord.event_id == event_id, EventFitRecord.workspace == ws))
            if row is None:
                row = EventFitRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws)
                session.add(row)
            row.summary, row.accounts, row.recommendation, row.scored_at, row.run_id = summary, accounts, str(output.get("recommendation") or "") or None, now, run.id
            for item in accounts:
                try:
                    company_id = uuid.UUID(str(item.get("company_id")))
                except ValueError:
                    continue
                motion, persona = str(item.get("motion") or "")[:8] or None, _persona_text(item.get("persona_match"))
                for p in (await session.scalars(select(EventParticipationRecord).where(EventParticipationRecord.event_id == event_id, EventParticipationRecord.company_id == company_id))).all():
                    p.motion, p.persona = motion or p.motion, persona or p.persona
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "scored": len(output.get("accounts") or []), "partial": partial}
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
    run.status, run.ended_at, run.error = status, now, error


async def build_rank(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """Accounts the team owns or works that are not on the event's list yet, for Studio to rank. Region and the free passes left come from the request."""
    event = await session.get(EventRecord, _event_of(run))
    if event is None:
        raise StudioError("That event was deleted before its ranking started.")
    request = run.request or {}
    region = str(request.get("region") or "").strip() or None
    going = {r.account_id for r in (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event.id, EventAccountRecord.review_state == "approved", EventAccountRecord.attending.is_(True)))).all() if r.account_id}
    going |= set((await session.scalars(select(EventParticipationRecord.company_id).where(EventParticipationRecord.event_id == event.id, EventParticipationRecord.rejected.is_(False)))).all())
    a = AccountRecord
    query = select(a).where(a.deleted_at.is_(None), a.assigned_to_id.is_not(None), a.id.not_in(going) if going else true()).order_by(a.icp_score.desc().nulls_last(), a.name).limit(CANDIDATES * 3)
    if region:
        query = query.where(a.region == region)
    accounts = (await session.scalars(query)).all()
    states = await match.states_of(session, [x.id for x in accounts])
    chosen = [x for x in accounts if states[x.id].group != v.NEW][:CANDIDATES]
    touched = dict((await session.execute(select(AccountRecord.id, last_touch_subquery(AccountRecord.id)).where(AccountRecord.id.in_([x.id for x in chosen])))).tuples().all()) if chosen else {}
    candidates = [{"company_id": str(x.id), "owner_id": str(x.assigned_to_id), "stage": states[x.id].deal_stage or states[x.id].status or states[x.id].group, "last_touch": touched[x.id].isoformat() if touched.get(x.id) else None, "persona": None} for x in chosen]
    data = {"event": _event_view(event), "region": region, "today": now.date().isoformat(), "attending_company_ids": [str(i) for i in going], "candidates": candidates, "passes_left": request.get("passes_left")}
    return {"data": json.dumps(data), "event_id": str(event.id)}


async def finish_rank(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Each ranked company becomes a row that is not attending, with its score and reason. A company already on the list is left as it is, and no owner is ever changed."""
    if output and run.ingested_at is None:
        event_id = _event_of(run)
        if await session.get(EventRecord, event_id) is not None:
            ws = workspace.current(session)
            rows = {r.account_id: r for r in (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event_id, EventAccountRecord.workspace == ws))).all() if r.account_id}
            added = 0
            for item in [i for i in (output.get("ranked") or []) if isinstance(i, dict)]:
                try:
                    company_id = uuid.UUID(str(item.get("company_id")))
                except ValueError:
                    continue
                account = await session.get(AccountRecord, company_id)
                if account is None or account.deleted_at is not None:
                    continue
                score = item.get("score") if isinstance(item.get("score"), int | float) else None
                row = rows.get(company_id)
                if row is not None and row.attending:
                    continue
                if row is None:
                    row = EventAccountRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, account_id=company_id, raw_name=account.name, raw_domain=account.domain, match_kind="domain", source="not_attending", attending=False,
                                             owner_ae_id=account.assigned_to_id, owner_sdr_id=account.sdr_id, created_at=now, updated_at=now)  # fmt: skip
                    session.add(row)
                    added += 1
                row.rank_score, row.rank_reason, row.offer_ticket = int(score) if score is not None else None, str(item.get("reason") or "") or None, bool(item.get("offer_ticket"))
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "ranked": len(output.get("ranked") or []), "partial": partial}
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
    run.status, run.ended_at, run.error = status, now, error


def now() -> datetime:
    return utc_now_naive()
