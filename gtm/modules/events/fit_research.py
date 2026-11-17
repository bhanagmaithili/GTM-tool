"""The ``events.fit_research`` Studio job (F2/F3; an agent, seeded OFF): research who took part in past editions and say whether the event is worth going to.

Marketing gives the event's name and website. The CRM sends them with what it holds (organiser, dates, place, expected cost, notes); Studio researches, grades each company's
evidence, runs the ICP and persona verdict and answers; the CRM stores the answer as the event's fit summary (event_fit_research) and shows it. It never proposes accounts and
changes no event, stage, account or owner. A Studio-suggested event can also arrive already carrying its answer (``intake``).
Payload (``data`` is a JSON string): ``{event_id, name, website, organiser, dates{start,end}, location, expected_cost{amount_cents,currency}, notes}``. Answer shape: see fit_research_schemas.
The old events.fit_score (participations, chunks of 50) is retired for this check; its endpoint and result stay readable (accounts_fit).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import config
from gtm.modules.events import vocabulary as v
from gtm.modules.events.fit_research_models import EventFitResearchRecord
from gtm.modules.events.fit_research_schemas import FitCompany, FitGate, FitResearch, FitSource, SuggestedEvent
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace

SLOT = "events.fit_research"
VERDICTS = ("go", "go_small", "skip")
EVIDENCE = ("named_person", "designation", "company_only", "audience_only")
GATES = (
    ("icp_accounts_right_persona", "ICP accounts with the right persona"),
    ("tier1_or_active_deal", "Tier 1 or active-deal accounts"),
    ("expected_meetings", "Expected meetings"),
    ("cost_per_expected_meeting", "Cost per expected meeting"),
)
COST_LIMIT_KEY = (
    "fit_cost_per_meeting_limit_cents"  # F5's setting; absent (or blank) means the cost gate reads "not set"
)


def _event_id(run: StudioRunRecord) -> uuid.UUID:
    return uuid.UUID(str((run.request or {}).get("event_id")))


async def queue(
    session: AsyncSession, event: EventRecord, now: datetime, *, started_by: uuid.UUID | None = None
) -> StudioRunRecord:
    """Ask for the fit check. 409 while the slot is off or a check is already running for this event. The caller commits."""
    return await fit.queue(session, event, SLOT, now, started_by=started_by)


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    event = await session.get(EventRecord, _event_id(run))
    if event is None:
        raise StudioError("That event was deleted before its fit check started.")
    data = {
        "event_id": str(event.id),
        "name": event.name,
        "website": event.website,
        "organiser": event.organiser,
        "dates": {
            "start": event.date_start.isoformat() if event.date_start else None,
            "end": event.date_end.isoformat() if event.date_end else None,
        },
        "location": event.location or event.city,
        "expected_cost": {"amount_cents": event.expected_cost_cents, "currency": event.currency},
        "notes": event.notes,
    }
    return {"data": json.dumps(data), "event_id": str(event.id)}


def _text(value: Any, limit: int) -> str | None:
    return (
        str(value).strip()[:limit] or None
        if isinstance(value, str | int | float) and not isinstance(value, bool)
        else None
    )


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def clean(answer: dict[str, Any]) -> dict[str, Any]:
    """Tolerant reading of the agent's answer: wrong types are dropped, never raised."""
    companies = []
    for c in (answer.get("companies") or [])[:1000]:
        if isinstance(c, dict):
            titles = [t.strip()[:120] for t in (c.get("titles") or []) if isinstance(t, str) and t.strip()][:10]
            evidence = c.get("evidence") if c.get("evidence") in EVIDENCE else None
            companies.append(
                {
                    "name": _text(c.get("name"), 200),
                    "domain": _text(c.get("domain"), 200),
                    "role": _text(c.get("role"), 40),
                    "edition": c.get("edition") if isinstance(c.get("edition"), int | str) else None,
                    "evidence": evidence,
                    "titles": titles,
                    "source_url": _text(c.get("source_url"), 1000),
                    "icp_verdict": _text(c.get("icp_verdict"), 40),
                    "persona_match": _text(
                        c.get("persona_match")
                        if not isinstance(c.get("persona_match"), bool)
                        else str(c["persona_match"]).lower(),
                        40,
                    ),
                    "crm_status": _text(c.get("crm_status"), 40),
                }
            )
    mix = (
        {
            k: int(n)
            for k, n in (answer.get("evidence_mix") or {}).items()
            if k in EVIDENCE and isinstance(n, int | float) and not isinstance(n, bool)
        }
        if isinstance(answer.get("evidence_mix"), dict)
        else {}
    )
    if not mix and companies:  # the agent gave no tally: count it from the list
        for c in companies:
            if c["evidence"]:
                mix[c["evidence"]] = mix.get(c["evidence"], 0) + 1
    sources = [
        {"url": s["url"][:1000], "title": _text(s.get("title"), 200)}
        for s in (answer.get("sources") or [])
        if isinstance(s, dict) and isinstance(s.get("url"), str) and s["url"].startswith(("http://", "https://"))
    ][:50]
    gates = answer.get("gates") if isinstance(answer.get("gates"), dict) else {}
    return {
        "verdict": answer.get("verdict") if answer.get("verdict") in VERDICTS else None,
        "why": _text(answer.get("why"), 1000),
        "gates": gates,
        "evidence_mix": mix,
        "confidence": answer.get("confidence") if answer.get("confidence") in ("high", "medium", "low") else None,
        "companies": companies,
        "sources": sources,
    }


async def store(
    session: AsyncSession,
    event_id: uuid.UUID,
    answer: dict[str, Any],
    now: datetime,
    *,
    run_id: uuid.UUID | None,
    source: str,
) -> EventFitResearchRecord:
    """Keep the answer as the event's fit summary (replacing an earlier one). The caller commits."""
    ws = workspace.current(session)
    row = await session.scalar(
        select(EventFitResearchRecord).where(
            EventFitResearchRecord.event_id == event_id, EventFitResearchRecord.workspace == ws
        )
    )
    if row is None:
        row = EventFitResearchRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws)
        session.add(row)
    got = clean(answer)
    row.verdict, row.why, row.gates, row.evidence_mix, row.confidence, row.companies, row.sources = (
        got["verdict"],
        got["why"],
        got["gates"],
        got["evidence_mix"],
        got["confidence"],
        got["companies"],
        got["sources"],
    )
    row.source, row.run_id, row.scored_at = source, run_id, now
    await session.flush()
    return row


async def finish(
    session: AsyncSession,
    run: StudioRunRecord,
    *,
    status: str,
    output: dict[str, Any] | None,
    error: str | None,
    now: datetime,
    partial: bool = False,
) -> None:
    """Keep the answer once (``ingested_at``); a replay changes nothing. Nothing else changes: no stage, account or owner."""
    if output and run.ingested_at is None:
        event_id = _event_id(run)
        if await session.get(EventRecord, event_id) is not None:
            await store(session, event_id, output, now, run_id=run.id, source="run")
        run.ingested_at = now
        run.counts = {
            **(run.counts or {}),
            "researched": len((output.get("companies") or []) if isinstance(output.get("companies"), list) else []),
            "partial": partial,
        }
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
    run.status, run.ended_at, run.error = status, now, error


async def intake(session: AsyncSession, body: SuggestedEvent, now: datetime) -> tuple[EventRecord, bool, bool]:
    """A Studio-suggested event arrives in Proposed WITH its fit summary. Returns (event, created, fit_stored).

    A repeat (same Studio id kept in the event's notes line, or the same name + start date) makes no second event and never changes the event a person made or edited; its
    fit summary is stored only when the event has none yet. Made without a signed-in user (Studio's service token), in the default workspace.
    """
    tag = f"[studio:{body.source_ref}]" if body.source_ref else None
    found = None
    if tag:
        found = await session.scalar(select(EventRecord).where(EventRecord.notes.like(f"%{tag}%")).limit(1))
    if found is None and body.date_start is not None:
        found = await session.scalar(
            select(EventRecord)
            .where(func.lower(EventRecord.name) == body.name.strip().lower(), EventRecord.date_start == body.date_start)
            .limit(1)
        )
    created = found is None
    if found is None:
        notes = "\n".join(x for x in (body.notes, tag) if x) or None
        found = EventRecord(
            id=uuid.uuid4(),
            name=body.name.strip(),
            website=(body.website or "").strip() or None,
            location=(body.location or "").strip() or None,
            date_start=body.date_start,
            date_end=body.date_end,
            edition_year=body.date_start.year if body.date_start else None,
            beacon_attending=False,
            beacon_people=[],
            notes=notes,
            pre_alerts_sent=[],
            created_at=now,
            updated_at=now,
            type="tradeshow",
            status=v.STATUSES[0],
            organiser=(body.organiser or "").strip() or None,
            expected_cost_cents=body.expected_cost_cents,
            currency=body.currency.upper(),
            booth_options=None,
        )
        session.add(found)
        await session.flush()
    has = await session.scalar(
        select(EventFitResearchRecord.id)
        .where(
            EventFitResearchRecord.event_id == found.id, EventFitResearchRecord.workspace == workspace.current(session)
        )
        .limit(1)
    )
    stored = False
    if body.fit and has is None:
        await store(session, found.id, body.fit, now, run_id=None, source="intake")
        stored = True
    return found, created, stored


async def view(session: AsyncSession, event: EventRecord) -> FitResearch:
    """The fit summary as the event page reads it. ``exists`` is what F4 and F6 test."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    last = (
        await session.scalars(
            select(StudioRunRecord)
            .where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.request["event_id"].astext == str(event.id))
            .order_by(StudioRunRecord.queued_at.desc())
            .limit(1)
        )
    ).first()
    out = FitResearch(
        event_id=event.id,
        slot_ready=bool(slot and slot.ready),
        running=bool(last and last.status in ACTIVE_RUN_STATES),
        run_status=last.status if last else None,
        run_error=last.error if last and last.status == "failed" else None,
    )
    row = await session.scalar(
        select(EventFitResearchRecord).where(
            EventFitResearchRecord.event_id == event.id, EventFitResearchRecord.workspace == workspace.current(session)
        )
    )
    if row is None:
        return out
    configured = (await config.get(session)).get(COST_LIMIT_KEY)
    limit_cents = configured if isinstance(configured, int | float) and not isinstance(configured, bool) else None
    gates = []
    stored = row.gates or {}
    for key, label in GATES:
        raw = stored.get(key)
        value = _number(raw.get("value")) if isinstance(raw, dict) else _number(raw)
        target = _number(raw.get("target")) if isinstance(raw, dict) else None
        note = None
        if key == "cost_per_expected_meeting":
            meetings = stored.get("expected_meetings")
            meetings = _number(meetings.get("value")) if isinstance(meetings, dict) else _number(meetings)
            if value is None and meetings and event.expected_cost_cents:
                value = round(
                    event.expected_cost_cents / 100 / meetings, 2
                )  # the CRM's own figure when the agent gave none: expected cost over expected meetings, in the event's currency
                note = f"Expected cost {event.currency} over expected meetings"
            if limit_cents is not None:
                target = limit_cents / 100
            elif target is None:
                note = (note + "; " if note else "") + "limit not set"
        gates.append(FitGate(key=key, label=label, value=value, target=target, note=note))
    out.exists, out.verdict, out.why, out.gates, out.evidence_mix = (
        True,
        row.verdict,
        row.why,
        gates,
        {k: int(n) for k, n in (row.evidence_mix or {}).items()},
    )
    out.confidence, out.scored_at, out.source = row.confidence, row.scored_at, row.source
    out.companies = [FitCompany(**c) for c in (row.companies or [])]
    out.sources = [FitSource(**s) for s in (row.sources or [])]
    return out
