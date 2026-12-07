"""Lead scoring API (Marketing admins). Scoring only sets a band: nothing here sends to an ad platform, and a lead's status is never changed except by a person (the existing overturn for a Not a fit)."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring import access, engine, review, rules, service
from gtm.modules.lead_scoring.models import LeadScoreHistoryRecord as History
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.modules.marketing_plan.access import MarketingAdmin, is_marketing_admin
from gtm.platform.db import DbSession
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/lead-scoring", tags=["lead-scoring"])
BANDS = {engine.HOT: "Hot", engine.READY: "Ready for SDR", engine.NURTURE: "P1 nurture", engine.LOW: "P2 low priority", engine.OUT: "Disqualified"}


class Reason(BaseModel):
    label: str
    points: int


class ScoredPerson(BaseModel):
    lead_id: uuid.UUID
    name: str
    company: str | None
    title: str | None
    source: str | None
    band: str = Field(description="hot, ready_for_sdr, p1_nurture, p2_low_priority or disqualified (a push to sales shows as ready_for_sdr).")
    band_label: str
    profile: int | None = Field(description="None when there is not enough data.")
    activity: int
    combined: int | None
    pushed: bool
    disqualified_for: str | None = None


class PeopleList(BaseModel):
    items: list[ScoredPerson]
    counts: dict[str, int]


class HistoryLine(BaseModel):
    at: str
    why: str
    band: str


class Why(BaseModel):
    person: ScoredPerson
    profile: list[Reason]
    activity: list[Reason]
    history: list[HistoryLine]
    push_reason: str | None = None


class PushIn(BaseModel):
    kind: Literal["engaging", "buying_signal", "priority_account", "other"] = Field("other", description="Engaging with us, Known buying signal, Priority account or Other (Other needs the line).")
    reason: str = Field("", max_length=1000, description="A line saying more; needed when the reason is Other.")


class SendBackIn(BaseModel):
    reason: str = Field(max_length=1000)


class PushState(BaseModel):
    pushed: bool
    reason: str | None = None
    by: str | None = None
    at: str | None = None
    can_send_back: bool = Field(False, description="This person is the SDR it was pushed to (or an admin).")


class WaitingLead(BaseModel):
    lead_id: uuid.UUID
    name: str
    company: str | None
    title: str | None
    source: str | None
    marked_by: str = Field(description="AI, Rule or A person.")
    reason: str
    profile: int | None
    activity: int


class OverturnIn(BaseModel):
    reason: str = Field(max_length=1000)


class Decided(BaseModel):
    result: str


class Recomputed(BaseModel):
    scored: int


def _person(lead: Lead, row: Score) -> ScoredPerson:
    band = service.shown_band(row)
    name = " ".join(x for x in (lead.first_name, lead.last_name) if x) or lead.email or "Unknown"
    return ScoredPerson(lead_id=lead.id, name=name, company=lead.company_name, title=lead.title, source=lead.form or lead.channel, band=band, band_label=BANDS.get(band, band), profile=row.profile, activity=row.activity, combined=row.combined, pushed=row.pushed_at is not None, disqualified_for=(row.reasons or {}).get("disqualified_for"))


@router.get("/people", response_model=PeopleList)
async def people(session: DbSession, _: access.MarketingReader, band: Literal["hot", "ready_for_sdr", "p1_nurture", "p2_low_priority", "disqualified"] | None = None, limit: int = Query(100, ge=1, le=500)) -> PeopleList:
    """Scored people, highest combined score first, with the count in each band. Run Recompute first to score the leads of the last six months."""
    rows = (await session.execute(select(Lead, Score).join(Score, Score.lead_id == Lead.id).where(Lead.is_test.is_(False)))).all()
    shown = [(lead, row) for lead, row in rows]
    counts = {b: 0 for b in BANDS}
    for _, row in shown:
        counts[service.shown_band(row)] = counts.get(service.shown_band(row), 0) + 1
    picked = [(lead, row) for lead, row in shown if band is None or service.shown_band(row) == band]
    picked.sort(key=lambda p: (p[1].combined if p[1].combined is not None else -999, p[1].scored_at), reverse=True)
    return PeopleList(items=[_person(lead, row) for lead, row in picked[:limit]], counts=counts)


@router.get("/leads/{lead_id}/why", response_model=Why)
async def why(lead_id: uuid.UUID, session: DbSession, _: access.MarketingReader) -> Why:
    """Why did this person get this score: every contribution with its points, and the history of changes. Scores the lead now."""
    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead doesn't exist.")
    row = await service.score_lead(session, lead, utc_now_naive())
    lines = (await session.scalars(select(History).where(History.lead_id == lead_id).order_by(History.at.desc()).limit(50))).all()
    await session.commit()
    reasons: dict[str, Any] = row.reasons or {}
    return Why(person=_person(lead, row), profile=[Reason(**r) for r in reasons.get("profile", [])], activity=[Reason(**r) for r in reasons.get("activity", [])], history=[HistoryLine(at=h.at.isoformat(timespec="seconds"), why=h.why, band=h.band) for h in lines], push_reason=row.push_reason)


@router.post("/leads/{lead_id}/push", response_model=ScoredPerson)
async def push(lead_id: uuid.UUID, body: PushIn, session: DbSession, actor: access.MarketingReader) -> ScoredPerson:
    """Push a person to Ready for SDR with a reason (the people named for it, and marketing admins; for an event contact, also the people named for events). Blocked for a disqualified person; the score is not changed."""
    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead doesn't exist.")
    await access.require(session, actor, "push", event_contact=str((lead.raw or {}).get("lead_type") or "") == "event")
    row = await service.push_to_sales(session, lead_id, body.reason, actor.user_id, utc_now_naive(), body.kind)
    await session.commit()
    return _person(lead, row)


@router.get("/leads/{lead_id}/push", response_model=PushState)
async def push_state(lead_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PushState:
    """Whether marketing pushed this person to sales, by whom and why, and whether the person asking may send them back (the SDR it went to, or an admin). Anyone else sees nothing."""
    lead = await session.get(Lead, lead_id)
    row = await session.get(Score, lead_id) if lead is not None else None
    if lead is None or row is None or row.pushed_at is None:
        return PushState(pushed=False)
    mine = actor.user_id == lead.assigned_to_id or actor.user_id == row.pushed_by_id or is_marketing_admin(actor) or actor.is_admin
    if not mine:
        return PushState(pushed=False)
    by = await session.scalar(select(UserRecord.name).where(UserRecord.id == row.pushed_by_id)) if row.pushed_by_id else None
    return PushState(pushed=True, reason=row.push_reason, by=by, at=row.pushed_at.isoformat(timespec="seconds"), can_send_back=actor.user_id == lead.assigned_to_id or actor.is_admin)


@router.post("/leads/{lead_id}/send-back", response_model=PushState)
async def send_back_push(lead_id: uuid.UUID, body: SendBackIn, session: DbSession, actor: CurrentActor) -> PushState:
    """The SDR a person was pushed to sends them back, with a reason; the marketer who pushed is told. Open to the SDR (not only the Marketing workspace); anyone else is refused."""
    await service.send_back(session, actor, lead_id, body.reason, utc_now_naive())
    await session.commit()
    return PushState(pushed=False)


@router.post("/recompute", response_model=Recomputed)
async def recompute(session: DbSession, _: MarketingAdmin) -> Recomputed:
    """Score every real lead of the last six months now (the same pass that runs nightly)."""
    count = await service.score_recent(session, utc_now_naive())
    await session.commit()
    return Recomputed(scored=count)


@router.get("/not-a-fit", response_model=list[WaitingLead])
async def not_a_fit_to_review(session: DbSession, _: access.MarketingReader) -> list[WaitingLead]:
    """Leads the rules or the AI marked Not a fit that no person has confirmed or overturned yet, oldest first. They stay out of routing until decided."""
    return [WaitingLead(**{k: v for k, v in row.items() if k != "marked_at"}) for row in await review.waiting(session)]


@router.post("/leads/{lead_id}/confirm-not-a-fit", response_model=Decided)
async def confirm_not_a_fit(lead_id: uuid.UUID, session: DbSession, actor: access.MarketingReader) -> Decided:
    """Confirm a Not a fit: the decision is final and the lead stays out of routing (the people named for it, and marketing admins)."""
    await access.require(session, actor, "not_a_fit")
    await review.confirm(session, actor, lead_id, utc_now_naive())
    await session.commit()
    return Decided(result="confirmed")


@router.post("/leads/{lead_id}/overturn-not-a-fit", response_model=Decided)
async def overturn_marked_not_a_fit(lead_id: uuid.UUID, body: OverturnIn, session: DbSession, actor: access.MarketingReader) -> Decided:
    """Overturn a Not a fit, with a reason: the lead follows the fit path in full, as the lead inbox's own overturn does."""
    await access.require(session, actor, "not_a_fit")
    result = await review.overturn(session, actor, lead_id, body.reason, utc_now_naive())
    await session.commit()
    return Decided(result=result)


class Me(BaseModel):
    rules: bool = Field(description="May change the scoring rules and score everyone now.")
    not_a_fit: bool
    push: bool
    send: bool
    budget_change: bool = False


class PeopleRoles(BaseModel):
    duties: dict[str, str] = Field(description="duty -> what it lets a person do")
    people: dict[str, list[uuid.UUID]]
    users: list[dict[str, str]] = Field(description="Active people to pick from: id and name.")


class PeopleRolesIn(BaseModel):
    people: dict[str, list[uuid.UUID]]


class RulesView(BaseModel):
    rules: dict[str, Any] = Field(description="The rules in force: the defaults with every saved change on top.")
    defaults: dict[str, Any]
    changed: list[str] = Field(description="The rules that differ from the defaults.")
    saved_by: str | None = None
    saved_at: str | None = None
    can_edit: bool = False


class RulesIn(BaseModel):
    rules: dict[str, Any] = Field(description="Any of the rules, each whole (a table or a list is sent in full). Left-out rules stay as they are.")


async def _rules_view(session: DbSession, actor: Actor) -> RulesView:
    saved = (await load_settings(session)).event_sweeps or {}
    meta = saved.get(rules.META_KEY) if isinstance(saved.get(rules.META_KEY), dict) else {}
    in_force = await service.rules_in_force(session)
    return RulesView(rules=in_force, defaults=rules.DEFAULTS, changed=[k for k in rules.DEFAULTS if in_force[k] != rules.DEFAULTS[k]], saved_by=meta.get("by"), saved_at=meta.get("at"), can_edit=is_marketing_admin(actor))


@router.get("/rules", response_model=RulesView)
async def get_rules(session: DbSession, actor: access.MarketingReader) -> RulesView:
    return await _rules_view(session, actor)


@router.put("/rules", response_model=RulesView)
async def put_rules(body: RulesIn, session: DbSession, actor: MarketingAdmin) -> RulesView:
    """Change scoring rules (marketing admins). Each rule is checked; one that can't be used refuses the whole save. People are re-scored by Recompute or the nightly pass, so this changes nothing on its own."""
    try:
        clean = rules.validate(body.rules)
    except rules.RulesError as error:
        raise Unprocessable(str(error)) from error
    row = await load_settings(session)
    kept = row.event_sweeps or {}
    row.event_sweeps = {**kept, rules.KEY: {**(kept.get(rules.KEY) if isinstance(kept.get(rules.KEY), dict) else {}), **clean}, rules.META_KEY: {"by": actor.name, "at": utc_now_naive().isoformat(timespec="seconds")}}
    await session.commit()
    return await _rules_view(session, actor)


@router.post("/rules/reset", response_model=RulesView)
async def reset_rules(session: DbSession, actor: MarketingAdmin) -> RulesView:
    """Back to the starting numbers of the scoring document."""
    row = await load_settings(session)
    kept = dict(row.event_sweeps or {})
    kept.pop(rules.KEY, None)
    kept[rules.META_KEY] = {"by": actor.name, "at": utc_now_naive().isoformat(timespec="seconds")}
    row.event_sweeps = kept
    await session.commit()
    return await _rules_view(session, actor)


@router.get("/me", response_model=Me)
async def me(session: DbSession, actor: access.MarketingReader) -> Me:
    """What this person may do on Lead scoring, so the screen shows only the buttons that work."""
    return Me(rules=is_marketing_admin(actor), not_a_fit=await access.may(session, actor, "not_a_fit"), push=await access.may(session, actor, "push", event_contact=True), send=await access.may(session, actor, "send"), budget_change=await access.may(session, actor, "budget_change"))


@router.get("/roles", response_model=PeopleRoles)
async def get_roles(session: DbSession, _: MarketingAdmin) -> PeopleRoles:
    users = (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name).limit(300))).all()
    return PeopleRoles(duties=access.DUTIES, people=await access.named(session), users=[{"id": str(u.id), "name": u.name} for u in users])


@router.put("/roles", response_model=PeopleRoles)
async def put_roles(body: PeopleRolesIn, session: DbSession, actor: MarketingAdmin) -> PeopleRoles:
    """Name the people for each duty (marketing admins). Admins are always allowed; an empty list means admins only."""
    await access.save(session, {k: [str(i) for i in v] for k, v in body.people.items()})
    from gtm.modules.email_replies import service as replies

    await replies.fill_owners(session)  # replies to mass and ABM emails that had no owner go to the people just named
    await session.commit()
    return await get_roles(session, actor)
