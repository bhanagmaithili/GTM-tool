"""Who has been asked, so two admins never pay for the same person (Rakesh, 12 Nov 2026).

A claim is per person, not per click: pressing Re-enrich claims each person it will look up (one running claim per person, enforced by a unique index), and a second press, at the same
moment or later, skips anyone already running, anyone looked up in the last 24 hours, and anyone the providers already said no to in the last 14 days, unless an admin says Try again anyway.
Nothing is charged for a skipped person. A claim that never finishes expires after 6 hours so a crash can't keep someone locked."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospect_runs.re_enrich_models import ReEnrichClaimRecord as Claim
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

RECENT = timedelta(hours=24)
NOT_FOUND_FOR = timedelta(days=14)
STALE = timedelta(hours=6)
RUNNING, DONE, EXPIRED = "running", "done", "expired"
FIELD = {"phone": "phone", "linkedin": "linkedin_url"}


@dataclass
class Standing:
    kind: str  # running, recent, not_found
    by: str | None
    at: datetime
    fields: list[str]

    def words(self) -> str:
        who = f" by {self.by}" if self.by else ""
        stamp = f"{self.at.day} {self.at:%b %H:%M} UTC"
        return {"running": f"being looked up now{who} (since {stamp})", "recent": f"looked up{who} on {stamp}", "not_found": f"tried, not found on {self.at.day} {self.at:%b}"}[self.kind]


async def expire_stale(session: AsyncSession, now: datetime) -> None:
    """Release claims older than 6 hours, unless their Studio run is still going: that one is still being looked up."""
    old = (await session.scalars(select(Claim).where(Claim.status == RUNNING, Claim.claimed_at < now - STALE))).all()
    if not old:
        return
    active = {str((run.request or {}).get("job_id")) for run in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["job_id"].astext.in_({row.job_id for row in old}), StudioRunRecord.status.in_(ACTIVE_RUN_STATES)))).all()}
    for row in old:
        if row.job_id not in active:
            row.status, row.finished_at = EXPIRED, now
    await session.flush()


def _missing_now(person: Any, fields: list[str]) -> list[str]:
    out = []
    for name in fields:
        if name == "phone" and (not (person.phone or "").strip() or person.phone_status == "invalid"):
            out.append("phone")
        if name == "linkedin" and not (person.linkedin_url or "").strip():
            out.append("linkedin")
    return out


async def standing(session: AsyncSession, contact_ids: list[uuid.UUID], fields: list[str], now: datetime) -> dict[uuid.UUID, Standing]:
    """Why a person shouldn't be asked again now, for those it applies to."""
    if not contact_ids:
        return {}
    await expire_stale(session, now)
    out: dict[uuid.UUID, Standing] = {}
    rows = (await session.scalars(select(Claim).where(Claim.contact_id.in_(contact_ids), Claim.status.in_((RUNNING, DONE))).order_by(Claim.claimed_at.desc()))).all()
    for row in rows:
        if row.contact_id in out and out[row.contact_id].kind == RUNNING:
            continue
        if row.status == RUNNING:
            out[row.contact_id] = Standing(RUNNING, row.claimed_by_name, row.claimed_at, list(row.asked or []))
            continue
        when = row.finished_at or row.claimed_at
        if row.contact_id in out:
            continue
        # Still missing something this press would ask for, after it was tried: the providers said no.
        tried = [name for name in (row.still_missing or []) if name in fields]
        if tried and now - when <= NOT_FOUND_FOR and set(tried) & set(row.asked or []):
            out[row.contact_id] = Standing("not_found", row.claimed_by_name, when, tried)
        elif now - when <= RECENT:
            out[row.contact_id] = Standing("recent", row.claimed_by_name, when, list(row.asked or []))
    return out


async def claim(session: AsyncSession, contact_ids: list[uuid.UUID], *, job_id: str, sequence_id: uuid.UUID | None, by_id: uuid.UUID, by_name: str, fields: list[str], forced: bool, now: datetime) -> list[uuid.UUID]:
    """The people this press won. Two presses at the same moment get disjoint sets: the unique index lets one insert per person succeed."""
    won: list[uuid.UUID] = []
    for contact_id in sorted(contact_ids, key=str):  # one order for everyone, so two presses never wait on each other
        got = await session.scalar(
            insert(Claim).values(id=uuid.uuid4(), contact_id=contact_id, sequence_id=sequence_id, job_id=job_id, claimed_by_id=by_id, claimed_by_name=by_name, claimed_at=now, status=RUNNING, asked=list(fields), forced=forced)
            .on_conflict_do_nothing(index_elements=[Claim.contact_id], index_where=text("status = 'running'")).returning(Claim.id)
        )  # fmt: skip
        if got is not None:
            won.append(contact_id)
    await session.flush()
    return won


async def finish(session: AsyncSession, job_id: str, now: datetime) -> int:
    """The job is over: each person it claimed is marked done with what was found and what is still missing."""
    rows = (await session.scalars(select(Claim).where(Claim.job_id == job_id, Claim.status == RUNNING).with_for_update())).all()
    for row in rows:
        person = await session.get(ProspectRecord, row.contact_id, populate_existing=True)
        missing = _missing_now(person, list(row.asked or [])) if person is not None else list(row.asked or [])
        row.status, row.finished_at, row.still_missing = DONE, now, missing
        row.found = [name for name in (row.asked or []) if name not in missing]
        # R3.3 (20 Nov 2026): a number found brings their latest skipped call step back; none found is said once, and the rep is no longer asked for one.
        if person is not None and "phone" in (row.asked or []):
            from gtm.modules.sequences import phone_steps

            await (phone_steps.still_no_number if "phone" in missing else phone_steps.number_found)(session, row.contact_id, now)
    await session.commit()
    return len(rows)


async def last(session: AsyncSession, sequence_id: uuid.UUID) -> Claim | None:
    return await session.scalar(select(Claim).where(Claim.sequence_id == sequence_id).order_by(Claim.claimed_at.desc()).limit(1))
