"""Score the people who arrived as leads: read what the CRM already knows (the lead, its account, its history), run the engine, keep the current score and, when it changed, one line of history with the reasons.

Scoring never sends anything to an ad platform and never changes a lead's status: it only sets a band. A person's own decision (Not a fit confirmed, a push to sales) is never overridden by the engine.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.content_plan import who_shows_up
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.lead_scoring import engine, rules
from gtm.modules.lead_scoring.models import LeadScoreHistoryRecord as History
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

WINDOW_DAYS = 180  # the nightly pass scores leads that arrived in the last half year; an older lead is scored when asked
SIGNAL_KINDS = ("demo_request", "contact_sales", "content_download", "event", "partnership")


def _naive(when: datetime) -> datetime:
    return when.astimezone(UTC).replace(tzinfo=None) if when.tzinfo else when


async def rules_in_force(session: AsyncSession) -> dict[str, Any]:
    saved = (await load_settings(session)).event_sweeps or {}
    return rules.merged(saved.get(rules.KEY) if isinstance(saved.get(rules.KEY), dict) else None)


def _is_competitor(lead: Lead, rivals: list[Any]) -> bool:
    hosts = {(lead.domain or "").lower().removeprefix("www."), (lead.email or "").rpartition("@")[2].lower()} - {""}
    name = (lead.company_name or "").strip().lower()
    return any((r.domain and any(h == r.domain or h.endswith("." + r.domain) for h in hosts)) or (name and name == r.name.lower()) for r in rivals)


async def _person(session: AsyncSession, lead: Lead, history: list[Event], rivals: list[Any]) -> engine.Person:
    account = await session.get(AccountRecord, lead.account_id) if lead.account_id else None
    said = next((e.summary for e in sorted(history, key=lambda e: e.at, reverse=True) if e.kind == "not_a_fit"), None)
    return engine.Person(
        title=lead.title, email=lead.email, employees=getattr(account, "employee_count", None), industry=getattr(account, "industry", None),
        revenue_usd=float(account.arr_estimate) if account is not None and account.arr_estimate is not None else None,  # the account's ARR estimate stands in for revenue (no revenue field is stored)
        not_a_fit=(said or "Marked Not a fit") if lead.status == "not_a_fit" else None, competitor=_is_competitor(lead, rivals),
    )  # fmt: skip


LOGGED = {"email_open": "Opened an email", "email_click": "Clicked a link in an email", "email_reply": "Replied to an email", "meeting_request": "Asked for a meeting by email", "not_interested": "Replied: not interested", "unsubscribe": "Unsubscribed", "page_visit": "Visited the website", "pricing_page": "Visited the pricing page", "case_study_page": "Read a case study"}
DAILY = ("page_visit", "pricing_page", "case_study_page")  # grouped by day: five visits in one day count once


def _logged(e: Event) -> engine.Signal | None:
    """An email or website event the CRM logged on the lead, as a scoring signal. An open through a privacy proxy (Apple Mail and the like) is logged but never scored."""
    if e.kind not in LOGGED or (e.kind == "email_open" and (e.detail or {}).get("proxy")):
        return None
    when = _naive(e.at)
    return engine.Signal(e.kind, when, f"{e.kind}-{when.date().isoformat()}" if e.kind in DAILY else str((e.detail or {}).get("ident") or e.id), LOGGED[e.kind])


def _signals(lead: Lead, history: list[Event]) -> list[engine.Signal]:
    out: list[engine.Signal] = []
    kind = str((lead.raw or {}).get("lead_type") or "other")
    if kind in SIGNAL_KINDS:
        out.append(engine.Signal(kind, _naive(lead.received_at), str(lead.id), {"demo_request": "Demo request", "contact_sales": "Contact sales form", "content_download": "Downloaded a report or ebook", "event": "Event or workshop", "partnership": "Partnership form"}[kind]))
    for e in history:
        sig = _logged(e)
        if sig is not None:
            out.append(sig)
        if e.kind == "event_captured" and kind != "event":
            out.append(engine.Signal("event", _naive(e.at), str(lead.id), "Event or workshop"))  # same id as the form's own event signal, so it counts once
    return out


def _view(person: engine.Person, got: engine.Scored) -> dict[str, Any]:
    return {"profile": [{"label": r.label, "points": r.points} for r in got.profile_reasons], "activity": [{"label": r.label, "points": r.points} for r in got.activity_reasons], "disqualified_for": got.disqualified_for, "profile_known": got.profile is not None}


async def score_lead(session: AsyncSession, lead: Lead, now: datetime, *, rule_set: dict[str, Any] | None = None, rivals: list[Any] | None = None) -> Score:
    """Score one lead now and keep it. A line of history is added only when the profile, the activity or the band changed."""
    rule_set = rule_set or await rules_in_force(session)
    rivals = rivals if rivals is not None else await who_shows_up.tracked_competitors(session)
    history = list((await session.scalars(select(Event).where(Event.lead_id == lead.id))).all())
    person = await _person(session, lead, history, rivals)
    got = engine.score(person, _signals(lead, history), now, rule_set)
    row = await session.get(Score, lead.id)
    changed = row is None or (row.profile, row.activity, row.band) != (got.profile, got.activity, got.band)
    if row is None:
        row = Score(lead_id=lead.id)
        session.add(row)
    row.profile, row.activity, row.combined, row.band, row.reasons, row.scored_at = got.profile, got.activity, got.combined, got.band, _view(person, got), now
    if got.band in (engine.HOT, engine.READY) and row.ready_at is None:
        row.ready_at = now
    if changed:
        session.add(History(id=uuid.uuid4(), lead_id=lead.id, at=now, profile=got.profile, activity=got.activity, band=got.band, why="Scored: " + (got.disqualified_for or f"profile {got.profile if got.profile is not None else 'not enough data'}, activity {got.activity}")))
    await session.flush()
    return row


async def score_recent(session: AsyncSession, now: datetime) -> int:
    """The nightly pass: score every real lead that arrived in the window (decay moves points day by day). Returns how many were scored."""
    rule_set, rivals = await rules_in_force(session), await who_shows_up.tracked_competitors(session)
    leads = (await session.scalars(select(Lead).where(Lead.is_test.is_(False), Lead.received_at >= now.replace(tzinfo=UTC) - timedelta(days=WINDOW_DAYS)))).all()
    for lead in leads:
        await score_lead(session, lead, now, rule_set=rule_set, rivals=rivals)
    return len(leads)


def shown_band(row: Score) -> str:
    """What the person shows as: pushed to sales is Ready for SDR whatever the score (never over a disqualification); otherwise the band the scores give."""
    return engine.READY if row.pushed_at is not None and row.band != engine.OUT else row.band


PUSH_KINDS = {"engaging": "Engaging with us", "buying_signal": "Known buying signal", "priority_account": "Priority account", "other": "Other"}


async def _blocked(session: AsyncSession, lead: Lead) -> str | None:
    """Why a person can't be pushed to sales, in words (None when they can): do-not-contact, or already with Sales (an SDR, an AE or an assigned owner)."""
    from gtm.modules.intake import account_state

    state = await account_state.of_lead(session, lead)
    unsubscribed = await session.scalar(select(Event.id).where(Event.lead_id == lead.id, Event.kind == "unsubscribe").limit(1))
    if state.dnd or state.prospect_dnd or unsubscribed:
        return "this person is on do-not-contact."
    if lead.assigned_to_id is not None or state.sdr_id is not None or state.owner_id is not None:
        who = state.sdr or state.owner
        return f"this person is with Sales{f' ({who})' if who else ''}."
    return None


async def _hand_to_sdr(session: AsyncSession, lead: Lead, text: str, now: datetime) -> None:
    """Routing picks the SDR (the account's own, else the rotation) and the SDR is told. With nobody to pick, the people who approve leads are told instead. Never stops the push."""
    from gtm.modules import demand_inbox
    from gtm.modules.intake import routing

    who = lead.company_name or lead.email or "A lead"
    try:
        async with session.begin_nested():
            got = await routing.suggest(session, lead.id)
            if got.assignee is not None:
                lead.assigned_to_id, lead.routing_reason = got.assignee.id, "pushed_by_marketing"
                if got.territory:
                    await routing.record_pick(session, got.assignee.id, got.territory)
                await demand_inbox.tell(session, [got.assignee.id], kind="pushed_by_marketing", title=f"Pushed by marketing: {who}, {text}", body="Marketing sent this person to you. Work it, or send it back with a reason.", url="/marketing-inbound", key=f"push:{lead.id}:{now:%Y%m%d%H%M%S}", workspace="sales")
            else:
                await demand_inbox.tell(session, await routing.approvers_to_tell(session), kind="pushed_by_marketing", title=f"Pushed by marketing, needs an SDR: {who}, {text}", body=got.detail, url="/marketing-inbound", key=f"push:{lead.id}:{now:%Y%m%d%H%M%S}", workspace="sales")
    except Exception:  # noqa: BLE001  telling people never undoes the push
        logging.getLogger(__name__).exception("pushed lead %s was not handed to an SDR", lead.id)


async def push_to_sales(session: AsyncSession, lead_id: uuid.UUID, reason: str, actor_id: uuid.UUID, now: datetime, kind: str = "other") -> Score:
    """Marketing sends a person to Ready for SDR with a reason (one of four, and a line). Blocked for a disqualified person (overturn the Not a fit first), for do-not-contact and for a person already with Sales; the score is not changed.
    Routing then picks the SDR, who is told."""
    if kind not in PUSH_KINDS:
        raise Unprocessable("Pick one of the reasons: " + ", ".join(PUSH_KINDS.values()) + ".")
    line = " ".join((reason or "").split())
    if kind == "other" and not line:
        raise Unprocessable("Say why: a push to sales needs a reason.")
    text = PUSH_KINDS[kind] + (f": {line}" if line else "")
    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead doesn't exist.")
    row = await score_lead(session, lead, now)
    if row.band == engine.OUT:
        raise Conflict(f"Can't push this person: {(row.reasons or {}).get('disqualified_for') or 'marked Not a fit'}. Overturn it first.")
    if (why := await _blocked(session, lead)) is not None:
        raise Conflict(f"Can't push: {why}")
    row.pushed_at, row.pushed_by_id, row.push_reason = now, actor_id, text[:1000]
    if row.ready_at is None:
        row.ready_at = now
    session.add(History(id=uuid.uuid4(), lead_id=lead.id, at=now, profile=row.profile, activity=row.activity, band=engine.READY, why=f"Pushed to sales: {text[:500]}", actor_id=actor_id))
    await session.flush()
    await _hand_to_sdr(session, lead, text, now)
    return row


async def send_back(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, reason: str, now: datetime) -> Score:
    """The SDR a person was pushed to sends them back, with a reason; the marketer who pushed is told. The push is cleared, so the person can be pushed again later with a new reason."""
    from gtm.modules import demand_inbox

    why = " ".join((reason or "").split())
    if not why:
        raise Unprocessable("Say why: sending a person back needs a reason.")
    lead = await session.get(Lead, lead_id)
    row = await session.get(Score, lead_id) if lead is not None else None
    if lead is None or row is None or row.pushed_at is None:
        raise Conflict("This person was not pushed by marketing.")
    if actor.user_id != lead.assigned_to_id and not actor.is_admin:
        raise Forbidden("Only the SDR this person was pushed to can send them back.")
    pusher = row.pushed_by_id
    row.pushed_at, row.pushed_by_id, row.push_reason = None, None, None
    lead.assigned_to_id = lead.routing_reason = None
    session.add(History(id=uuid.uuid4(), lead_id=lead.id, at=now, profile=row.profile, activity=row.activity, band=row.band, why=f"Sent back by {actor.name}: {why[:500]}", actor_id=actor.user_id))
    session.add(Event(id=uuid.uuid4(), lead_id=lead.id, at=now, kind="sent_back", summary=f"Sent back to marketing by {actor.name}: {why[:500]}", actor_id=actor.user_id))
    await demand_inbox.tell(session, [pusher], kind="push_sent_back", title=f"Sent back by {actor.name}: {lead.company_name or lead.email}", body=why[:500], url=f"/marketing/workflows/lead-scoring?lead={lead.id}", key=f"sentback:{lead.id}:{now:%Y%m%d%H%M%S}")
    await session.flush()
    return row
