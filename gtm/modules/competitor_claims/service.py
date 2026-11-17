"""Competitor claims: who may do what, what makes a claim usable, and the check content uses. Nothing here sends anything."""
from __future__ import annotations

import calendar
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.competitor_claims.models import CompetitorClaimEventRecord as Event
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Claim
from gtm.modules.competitor_claims.schemas import ClaimEvent, CompetitorClaim, CompetitorClaimDetail, ClaimUseCheck
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

FIELDS = ("competitor", "claim", "source_url", "evidence", "seen_on", "expires_on")
CONTENT = ("competitor", "claim", "source_url", "expires_on")  # what an approval covers: changing one of these sends an approved claim back to draft
LABELS = {"competitor": "competitor", "claim": "wording", "source_url": "source", "evidence": "evidence", "seen_on": "seen on", "expires_on": "expires on"}
SHELF_LIFE_MONTHS = 6


def require_marketing(actor: Actor) -> None:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Competitor claims are for the Marketing team.")


def today() -> date:
    return utc_now_naive().date()


def six_months_after(day: date) -> date:
    """The default end date: the same day six months on (the last day of the month when that day does not exist)."""
    month = day.month - 1 + SHELF_LIFE_MONTHS
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def effective(claim: Claim, now: date | None = None) -> str:
    """The status as of today: an approved claim past its end date has expired."""
    if claim.status == "approved" and claim.expires_on < (now or today()):
        return "expired"
    return claim.status


def usable(claim: Claim) -> bool:
    return effective(claim) == "approved"


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def product_holder(session: AsyncSession) -> uuid.UUID | None:
    """The person an admin named for the product role in the approval settings; None until Rakesh names one."""
    from gtm.modules.content import chains  # here, not at the top: content's own checks import this module

    who = (await chains.holders(session)).get("product")
    return uuid.UUID(who) if who else None


def may_approve(actor: Actor, claim: Claim, holder: uuid.UUID | None) -> bool:
    """The product reviewer or an admin, never the author unless an admin (the same rule as facts: an admin may approve their own)."""
    if actor.is_admin:
        return True
    return holder is not None and actor.user_id == holder and claim.created_by_id != actor.user_id


async def items(session: AsyncSession, actor: Actor, claims: list[Claim]) -> list[CompetitorClaim]:
    ids = {u for c in claims for u in (c.created_by_id, c.approved_by_id) if u}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    holder = await product_holder(session)
    return [CompetitorClaim(
        id=c.id, competitor=c.competitor, claim=c.claim, source_url=c.source_url, evidence=c.evidence, seen_on=c.seen_on, expires_on=c.expires_on, external_id=c.external_id,
        status=effective(c), recorded_status=c.status, usable=usable(c), can_approve=c.status == "draft" and may_approve(actor, c, holder), approved_by=_ref(people.get(c.approved_by_id)), approved_at=c.approved_at,
        created_by=_ref(people.get(c.created_by_id)), created_at=c.created_at, updated_at=c.updated_at) for c in claims]  # fmt: skip


async def detail(session: AsyncSession, actor: Actor, claim: Claim) -> CompetitorClaimDetail:
    rows = (await session.scalars(select(Event).where(Event.claim_id == claim.id).order_by(Event.created_at, Event.id))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({e.by_id for e in rows if e.by_id})))).all()} if rows else {}
    events = [ClaimEvent(id=e.id, kind=e.kind, by=_ref(people.get(e.by_id)), body=e.body, created_at=e.created_at) for e in rows]
    return CompetitorClaimDetail(**(await items(session, actor, [claim]))[0].model_dump(), events=events)


async def get(session: AsyncSession, claim_id: uuid.UUID) -> Claim:
    claim = await session.get(Claim, claim_id)
    if claim is None:
        raise NotFound("That claim doesn't exist.")
    return claim


def log(session: AsyncSession, claim: Claim, actor: Actor, kind: str, body: str | None = None) -> None:
    session.add(Event(claim_id=claim.id, kind=kind, by_id=actor.user_id, body=body, created_at=utc_now_naive()))
    claim.updated_at = utc_now_naive()


def describe(old: dict, new: dict) -> str | None:
    """'wording: A -> B; source: (none) -> https://...' for what changed, None when nothing did."""
    shown = lambda v: str(v) if v not in (None, "") else "(none)"  # noqa: E731
    parts = [f"{LABELS[f]}: {shown(old[f])} -> {shown(new[f])}" for f in FIELDS if old[f] != new[f]]
    return "; ".join(parts) or None


def need_open(claim: Claim) -> None:
    if claim.status == "retired":
        raise Conflict("A retired claim is final: record a new one.")


def check_approvable(claim: Claim, actor: Actor, holder: uuid.UUID | None) -> None:
    """Approval needs the source, a live end date, and the product reviewer or an admin (never the author unless an admin)."""
    if claim.status != "draft":
        raise Conflict("Only a draft claim can be approved.")
    if not claim.source_url:
        raise Unprocessable("Add the source before approving: a link to the page or pricing sheet where it was seen.")
    if claim.expires_on < today():
        raise Unprocessable("That claim has already expired: change its end date first.")
    if not may_approve(actor, claim, holder):
        if claim.created_by_id == actor.user_id and holder == actor.user_id:
            raise Conflict("Someone else has to approve this.")
        raise Forbidden("Only the product reviewer or an admin approves a competitor claim." + ("" if holder else " Nobody is named for the product role yet: an admin can name them in the approval settings."))


async def competitors(session: AsyncSession) -> list[str]:
    """Every competitor named so far, for the picker (typed once, picked after)."""
    rows = (await session.scalars(select(Claim.competitor).distinct().order_by(Claim.competitor))).all()
    return sorted({r.strip() for r in rows}, key=str.lower)


async def use_check(session: AsyncSession, claim_ids: list[uuid.UUID]) -> ClaimUseCheck:
    """May content use all of these? Only approved, unexpired claims pass; each one that fails says why."""
    rows = {c.id: c for c in (await session.scalars(select(Claim).where(Claim.id.in_(set(claim_ids))))).all()}
    why = {"draft": "isn't approved yet", "expired": "has expired", "retired": "was retired"}
    reasons = []
    for claim_id in claim_ids:
        claim = rows.get(claim_id)
        if claim is None:
            reasons.append(f"{claim_id}: that competitor claim doesn't exist")
        elif not usable(claim):
            reasons.append(f"“{claim.claim[:60]}”: {why[effective(claim)]}")
    return ClaimUseCheck(ok=not reasons, reasons=reasons)
