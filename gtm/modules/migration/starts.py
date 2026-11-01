"""The three start buttons, Release held accounts and the prospecting lock (spec 31.16, 31.17). Nothing that spends credits starts until Rakesh clicks, and prospecting not until existing data is in."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration.models import MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import StartButton
from gtm.modules.migration.vocabulary import DONE, INTENT, M2B, M5, M6, M7, M8, PROSPECTING, RESOURCING, STUDIO_STARTERS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

BUTTONS: tuple[tuple[str, str, str], ...] = ((INTENT, "Start intent (M6)", M6), (RESOURCING, "Start re-sourcing (M8)", M8), (PROSPECTING, "Start prospecting (M7)", M7))
RELEASE = "release"
# Sourcing 1 has no domain lookup yet, so M8's request would start a full research run. Shut until Studio has one.
RESOURCING_NOT_READY = "Not ready: Sourcing 1 can't look up a domain yet, so this would start a full research run."
_OWNERS = text(
    """
    SELECT DISTINCT u.id, u.name FROM migration_account_plan p CROSS JOIN LATERAL jsonb_array_elements_text(coalesce(p.detail->'owners', '[]'::jsonb)) AS owner(id)
    JOIN users u ON u.id = owner.id::uuid ORDER BY u.name
    """
)


def started_at(state: MigrationSettingsRecord, which: str) -> datetime | None:
    return getattr(state, f"{which}_started_at")


def started_by(state: MigrationSettingsRecord, which: str) -> uuid.UUID | None:
    return getattr(state, f"{which}_started_by")


def mark_started(state: MigrationSettingsRecord, which: str, by: uuid.UUID, now: datetime) -> None:
    setattr(state, f"{which}_started_at", now)
    setattr(state, f"{which}_started_by", by)
    state.updated_at = now


def prospecting_blocker(jobs: dict[str, MigrationJobRecord]) -> str | None:
    """Why prospecting can't start yet, in words for the page. Eligibility has to have run since the import, or it's counting without it."""
    imported, plan = jobs[M2B], jobs[M5]
    if imported.status != DONE:
        return "Waiting for existing data: import the folder first (M2b), so no credits go on what Beacon already has."
    if plan.status != DONE or (imported.finished_at and plan.finished_at and plan.finished_at < imported.finished_at):
        return "Dedupe, history and eligibility are running again over the imported data (M3 to M5)."
    return None


async def prospecting_held(session: AsyncSession) -> str | None:
    found = {job.key: job for job in (await session.scalars(select(MigrationJobRecord).where(MigrationJobRecord.key.in_((M2B, M5))).execution_options(populate_existing=True))).all()}
    return prospecting_blocker(found)


def buttons(state: MigrationSettingsRecord, jobs: dict[str, MigrationJobRecord], email: str) -> list[StartButton]:
    allowed = email.lower() in STUDIO_STARTERS
    found = []
    for which, label, job in BUTTONS:
        why = None
        if state.snapshot_confirmed_at is None:
            why = "Confirm the snapshot first."
        elif which == PROSPECTING:
            why = prospecting_blocker(jobs)
        elif which == RESOURCING:
            why = RESOURCING_NOT_READY
        if why is None and not allowed:
            why = "Only Rakesh can start this."
        at = started_at(state, which)
        found.append(StartButton(key=which, label=label, job=job, started_at=at, can_click=at is None and why is None, why_not=None if at else why))
    return found


def release_button(jobs: dict[str, MigrationJobRecord], email: str, held: int) -> StartButton | None:
    """Part 2. It's only there while something's held, and M3 to M5 have to have caught up with what was imported (spec 31.17)."""
    if not held:
        return None
    why = prospecting_blocker(jobs)
    if why is None and email.lower() not in STUDIO_STARTERS:
        why = "Only Rakesh can release held accounts."
    return StartButton(key=RELEASE, label="Release held accounts", job=M7, started_at=None, can_click=why is None, why_not=why)


async def hold_choices(session: AsyncSession) -> list[PersonRef]:
    return [PersonRef(id=row.id, name=row.name) for row in (await session.execute(_OWNERS)).all()]


async def held_people(session: AsyncSession, state: MigrationSettingsRecord) -> list[PersonRef]:
    ids = [uuid.UUID(str(user)) for user in state.held_user_ids or []]
    if not ids:
        return []
    return [PersonRef(id=row.id, name=row.name) for row in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)).order_by(UserRecord.name))).all()]
