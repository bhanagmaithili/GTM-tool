"""The ``events.fit_research`` Studio job (F2/F3; an agent, seeded OFF): research who took part in past editions and say whether the event is worth going to.

Marketing gives the event's name and website. The CRM sends them with what it holds (organiser, dates, place, expected cost, notes); Studio researches, grades each company's
evidence, runs the ICP and persona verdict and answers; the CRM stores the answer as the event's fit summary (event_fit_research) and shows it. It never proposes accounts and
changes no event, stage, account or owner. A Studio-suggested event can also arrive already carrying its answer (``intake``).
Payload (``data`` is a JSON string): ``{event:{name, website, organiser, start_date, end_date, location, notes}, event_id, crm_run_id, expected_cost (a plain number in the event's currency, null when none), expected_cost_detail{amount, amount_cents, currency}, own_domain:'beacon.li', max_qualify: 45}``.
Answer shape: see fit_research_schemas. On receipt the CRM joins its own data to each company (fit_join: our CRM data never leaves the CRM), computes who is Tier 1 or in an active deal, lists conflicts and computes the FINAL verdict from the thresholds
in Settings > Events (``final_verdict``); the research agent's own verdict is kept as ``research_verdict``.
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
from gtm.modules.events import config, fit_join, fit_verdict
from gtm.modules.events.fit_verdict import (  # noqa: F401  (re-exported: callers and tests use these through fit_research)
    EVIDENCE, ICP, PERSONA, TARGET_ICP, VERDICTS, _gate_number, _limit, _number, clean, conflicts_of, final_verdict, join_crm, registrable,
)
from gtm.modules.events import vocabulary as v
from gtm.modules.events.fit_research_models import EventFitResearchRecord
from gtm.modules.events.fit_research_schemas import FitCompany, FitConflict, FitGate, FitResearch, FitSource, SuggestedEvent
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import WRONG_KIND_MESSAGE, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace
from gtm.platform.errors import Conflict

SLOT = "events.fit_research"
BEACON_DOMAIN = fit_verdict.BEACON_DOMAIN
GATES = fit_verdict.GATES
COUNTS = fit_verdict.COUNTS
MAX_QUALIFY = fit_verdict.MAX_QUALIFY


def _event_id(run: StudioRunRecord) -> uuid.UUID:
    return uuid.UUID(str((run.request or {}).get("event_id")))


def usable(companies: object, why: object) -> bool:
    """A fit result the CRM can use: it names at least one company, or the agent says why it found none. An empty answer with no reason (a run that did not really happen)
    is 'no usable result': it never reads as Skip, has no gates or decision, and does not count as the fit summary the Qualified gate asks for."""
    return bool(companies) or bool(str(why or "").strip())


async def queue(
    session: AsyncSession, event: EventRecord, now: datetime, *, started_by: uuid.UUID | None = None
) -> StudioRunRecord:
    """Ask for the fit check. 409 while the slot is off, set up as the wrong kind, or a check is already running for this event. The caller commits."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is not None and slot.kind != "workflow":
        raise Conflict(f"The {SLOT} slot is set up as {slot.kind}. {WRONG_KIND_MESSAGE}")
    return await fit.queue(session, event, SLOT, now, started_by=started_by)


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """The input to the research agent: only what it needs to research the event. None of our CRM data goes out."""
    event = await session.get(EventRecord, _event_id(run))
    if event is None:
        raise StudioError("That event was deleted before its fit check started.")
    data = {
        "event": {
            "name": event.name,
            "website": event.website,
            "organiser": event.organiser,
            "start_date": event.date_start.isoformat() if event.date_start else None,
            "end_date": event.date_end.isoformat() if event.date_end else None,
            "location": event.location or event.city,
            "notes": event.notes,
        },
        "event_id": str(event.id),
        "crm_run_id": str(run.id),
        # Studio's 'Run input' reads expected_cost as a plain NUMBER (Number(expected_cost) || null): an object became NaN -> null and no cost per meeting was ever worked out.
        # So the amount is a top-level number in the event's own currency (major units, null when none), and the detail keeps the old object under its own key.
        "expected_cost": round(event.expected_cost_cents / 100, 2) if event.expected_cost_cents is not None else None,
        "expected_cost_detail": {
            "amount": round(event.expected_cost_cents / 100, 2) if event.expected_cost_cents is not None else None,
            "amount_cents": event.expected_cost_cents,
            "currency": event.currency,
        },
        "own_domain": BEACON_DOMAIN,
        "max_qualify": MAX_QUALIFY,
    }
    return {"data": json.dumps(data), "event_id": str(event.id)}


async def store(
    session: AsyncSession,
    event_id: uuid.UUID,
    answer: dict[str, Any],
    now: datetime,
    *,
    run_id: uuid.UUID | None,
    source: str,
) -> EventFitResearchRecord:
    """Keep the answer as the event's fit summary (replacing an earlier one): ONE row per event, which F6 reads the companies from. The caller commits.

    The CRM joins its own data to each company, counts Tier 1 or active-deal accounts, lists conflicts and computes the final verdict from the settings; the agent's verdict is kept as ``research_verdict``.
    """
    ws = workspace.current(session)
    row = await session.scalar(select(EventFitResearchRecord).where(EventFitResearchRecord.event_id == event_id, EventFitResearchRecord.workspace == ws))
    if row is None:
        row = EventFitResearchRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws)
        session.add(row)
    got = clean(answer)
    list_loaded = await join_crm(session, got["companies"])
    settings = await config.get(session)
    t = config.fit_thresholds(settings)
    event = await session.get(EventRecord, event_id)
    agent = got["gates"]
    icp = _gate_number(agent, "icp_with_persona")
    if icp is None:  # the agent gave no figure: count it from the list
        icp = float(sum(1 for c in got["companies"] if c["icp_verdict"] in TARGET_ICP and c["persona_match"] == "yes"))
    tier1 = sum(1 for c in got["companies"] if (c["crm"] or {}).get("tier1") or (c["crm"] or {}).get("open_deal"))
    meetings = _gate_number(agent, "expected_meetings")
    cost = _gate_number(agent, "cost_per_meeting")
    cost_note = None
    if cost is None and meetings and event is not None and event.expected_cost_cents:
        cost = round(event.expected_cost_cents / 100 / meetings, 2)  # the CRM's own figure when the agent gave none: expected cost over expected meetings, in the event's currency
        cost_note = f"Expected cost {event.currency} over expected meetings"
    limit, limit_currency, comparable = _limit(settings, event)
    verdict = final_verdict(got["research_verdict"], icp, tier1, cost, limit if comparable else None, t)
    row.verdict, row.research_verdict, row.why = verdict, got["research_verdict"], got["why"]
    row.gates = {"icp_with_persona": {"value": icp}, "tier1_or_deal": {"value": tier1}, "expected_meetings": {"value": meetings}, "cost_per_meeting": {"value": cost, "note": cost_note},
                 **{k: _gate_number(agent, k) for k in COUNTS if _gate_number(agent, k) is not None}}  # fmt: skip
    row.thresholds = {**t, "cost_limit": {"amount": limit, "currency": limit_currency} if limit is not None else None, "cost_limit_comparable": comparable, "tier1_list_loaded": list_loaded}
    row.evidence_mix, row.confidence, row.complete, row.audience_profile, row.own_commitment = got["evidence_mix"], got["confidence"], got["complete"], got["audience_profile"], got["own_commitment"]
    row.companies, row.sources, row.conflicts = got["companies"], got["sources"], conflicts_of(got["companies"])
    graded = [c["name"] or c["domain"] for c in got["companies"] if c["icp_verdict"] == "competitor" and (c["name"] or c["domain"])]  # a company graded 'competitor' is never a target: it is listed here instead
    row.competitors_present = list(dict.fromkeys([*got["competitors_present"], *graded]))[:50]
    row.themes, row.gaps, row.issues = got["themes"], got["gaps"], got["issues"]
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
        row = None
        if await session.get(EventRecord, event_id) is not None:
            row = await store(session, event_id, output, now, run_id=run.id, source="run")
        run.ingested_at = now
        run.counts = {
            **(run.counts or {}),
            "researched": len(row.companies) if row is not None else 0,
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
            workspace=workspace.current(session),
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
        select(EventFitResearchRecord).where(EventFitResearchRecord.event_id == event.id, EventFitResearchRecord.workspace == workspace.current(session))
    )
    if row is None:
        return out
    if not usable(row.companies, row.why):
        out.exists, out.usable = True, False  # shown as 'No usable result': no verdict, no gates, no decision (computed here; the stored row is untouched)
        out.scored_at = row.scored_at
        return out
    t = row.thresholds or {}
    limit = t.get("cost_limit") if isinstance(t.get("cost_limit"), dict) else None
    loaded = await fit_join.tier1_list_loaded(session)
    stored = row.gates or {}
    gates = []
    for key, label in GATES:
        raw = stored.get(key)
        value = _number(raw.get("value")) if isinstance(raw, dict) else _number(raw)
        note = raw.get("note") if isinstance(raw, dict) else None
        target = small = None
        if key == "icp_with_persona":
            target, small = _number(t.get("fit_go_icp")), _number(t.get("fit_small_icp"))
        elif key == "tier1_or_deal":
            target, small = _number(t.get("fit_go_tier1")), _number(t.get("fit_small_tier1"))
            if not loaded:
                note = "Tier 1 list not loaded yet: only active and open deals are counted."
        elif key == "cost_per_meeting":
            if limit and limit.get("amount") is not None:
                target = _number(limit.get("amount"))
                if not t.get("cost_limit_comparable", True):
                    note = (note + "; " if note else "") + f"limit is in {limit.get('currency')}, not compared"
            else:
                note = (note + "; " if note else "") + "limit not set"
        gates.append(FitGate(key=key, label=label, value=value, target=target, small_target=small, note=note))
    out.exists, out.verdict, out.research_verdict, out.why, out.gates = True, row.verdict, row.research_verdict, row.why, gates
    out.evidence_mix = {k: int(n) for k, n in (row.evidence_mix or {}).items()}
    out.counts = {k: int(stored[k]) for k in COUNTS if isinstance(stored.get(k), int | float) and not isinstance(stored.get(k), bool)}
    out.thresholds = {k: int(t[k]) for k in ("fit_go_icp", "fit_go_tier1", "fit_small_icp", "fit_small_tier1") if isinstance(t.get(k), int)}
    out.tier1_list_loaded = loaded
    out.confidence, out.complete, out.audience_profile, out.own_commitment = row.confidence, bool(row.complete), row.audience_profile, row.own_commitment
    out.conflicts = [FitConflict(**c) for c in (row.conflicts or []) if isinstance(c, dict) and c.get("kind") in ("target_but_set_aside", "excluded_but_in_play")]
    out.competitors_present, out.themes, out.gaps, out.issues = list(row.competitors_present or []), list(row.themes or []), list(row.gaps or []), list(row.issues or [])
    out.scored_at, out.source = row.scored_at, row.source
    out.companies = [_company_view(c) for c in (row.companies or []) if isinstance(c, dict)]
    out.sources = [FitSource(**x) for x in (row.sources or [])]
    return out


def _company_view(c: dict[str, Any]) -> FitCompany:
    crm = c.get("crm") if isinstance(c.get("crm"), dict) else {}
    plain = {k: val for k, val in c.items() if k in FitCompany.model_fields and k not in ("in_crm", "crm_status")}
    try:
        account_id = uuid.UUID(str(crm["account_id"])) if crm.get("account_id") else None
    except ValueError:
        account_id = None
    return FitCompany(
        **plain, in_crm=crm.get("in_crm"), crm_status=crm.get("status"), crm_account_id=account_id, crm_icp_tier=crm.get("icp_tier"), crm_abm_tier=crm.get("abm_tier"), crm_tier1=crm.get("tier1"),
        crm_deal_stage=crm.get("deal_stage"), crm_deal_owner=crm.get("deal_owner"), crm_owner=crm.get("owner"), crm_not_a_fit=crm.get("not_a_fit"), crm_do_not_target=crm.get("do_not_target"),
        crm_do_not_contact=crm.get("do_not_contact"), crm_recotap_tier=crm.get("recotap_tier"), crm_recotap_score=crm.get("recotap_score"),
    )  # fmt: skip
