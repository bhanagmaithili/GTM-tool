"""Who's been told what, and how each person got on with their simulations (spec 32.4, 32.6)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.training.models import ReleaseRecord, ReleaseSeenRecord, TrainingProgressRecord
from gtm.modules.training.schemas import ProgressBody, ReleaseRow, ReleaseView, SimulationRow, SimulationStatus, TrainingHome, TrainingReport, UserRow, WrongStep
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform import workspace
from gtm.platform.identity import UserRecord, capabilities_for

ANNIE = "annie@beacon.li"
LATER_LIMIT = 3
_SHOWN_WRONG_STEPS = 20
_r = ReleaseRecord
_s = ReleaseSeenRecord
_p = TrainingProgressRecord


def personas_of(*, role: str, email: str | None, is_admin: bool = False, partner: bool = False, marketing: bool = False) -> set[str]:
    """Who a note or simulation is for. ``partner`` is anyone who works in Partnerships (spec 46.14), whatever their role.
    ``marketing`` is anyone who works in Marketing by the marketing roles or a personal grant; admins don't get it by role."""
    found: set[str] = {"partner"} if partner else set()
    if marketing:
        found.add("marketing")
    if role in ("ae", "sales_head"):
        found.add("ae")
    if role == "sdr":
        found.add("sdr")
    if role in ("marketing", "marketing_head"):
        found.add("marketing")
    if is_admin or role in ("admin", "superadmin", "ceo"):
        found.add("admin")
    if (email or "").lower() == ANNIE:
        found.add("annie")
    return found


def _mine(release: ReleaseRecord, personas: set[str]) -> list[str]:
    who = release.simulation_personas or {}
    return [simulation for simulation in release.simulation_ids or [] if personas & set(who.get(simulation) or [])]


def _affects(release: ReleaseRecord, personas: set[str]) -> bool:
    return bool(personas & set(release.notes_by_persona or {})) or bool(_mine(release, personas))


def _view(release: ReleaseRecord, personas: set[str]) -> ReleaseView:
    return ReleaseView(id=release.id, version=release.version, released_at=release.released_at, title=release.title, notes=release.notes_by_persona or {}, simulation_ids=release.simulation_ids or [], mine=_mine(release, personas), required=release.required, required_by=release.required_by)


async def _partner_team(session: AsyncSession, users: list[UserRecord]) -> set[uuid.UUID]:
    return {user.id for user in users if workspace.CAPABILITY in await capabilities_for(session, user.role, user.id)}


def _works_in_marketing(role: str, capabilities: Any) -> bool:
    """Holds Marketing and isn't an admin who has it only as one (a marketing role, or a personal grant to anyone else)."""
    return workspace.CAPABILITIES[workspace.MARKETING] in capabilities and role not in ("admin", "superadmin", "ceo")


async def _marketing_team(session: AsyncSession, users: list[UserRecord]) -> set[uuid.UUID]:
    return {user.id for user in users if _works_in_marketing(user.role, await capabilities_for(session, user.role, user.id))}


async def _progress(session: AsyncSession, user_id: uuid.UUID) -> dict[str, list[TrainingProgressRecord]]:
    rows = (await session.scalars(select(_p).where(_p.user_id == user_id).order_by(_p.started_at))).all()
    found: dict[str, list[TrainingProgressRecord]] = {}
    for row in rows:
        found.setdefault(row.simulation_id, []).append(row)
    return found


async def home(session: AsyncSession, actor: Actor) -> TrainingHome:
    personas = personas_of(role=actor.role, email=actor.email, is_admin=actor.is_admin, partner=workspace.CAPABILITY in actor.capabilities, marketing=_works_in_marketing(actor.role, actor.capabilities))
    releases = list((await session.scalars(select(_r).order_by(_r.released_at.desc(), _r.version.desc()))).all())
    progress = await _progress(session, actor.user_id)
    done = {simulation for simulation, rows in progress.items() if any(row.completed_at for row in rows)}
    seen = {row.release_id: row for row in (await session.scalars(select(_s).where(_s.user_id == actor.user_id))).all()}
    mine = [release for release in releases if _affects(release, personas)]
    pending = [release for release in mine if set(_mine(release, personas)) - done]
    # "Later" brings it back at the next login, up to three times. After that it's only the dot.
    whats_new = [release for release in pending if (seen[release.id].later_count if release.id in seen else 0) < LATER_LIMIT]
    required = [simulation for release in mine if release.required for simulation in _mine(release, personas) if simulation not in done]
    statuses = [
        SimulationStatus(simulation_id=simulation, status="completed" if simulation in done else "in_progress", completed_at=max((row.completed_at for row in rows if row.completed_at), default=None))
        for simulation, rows in progress.items()
    ]
    return TrainingHome(personas=sorted(personas), releases=[_view(release, personas) for release in releases], statuses=statuses, whats_new=[_view(release, personas) for release in whats_new], has_new=bool(pending), required=list(dict.fromkeys(required)))


async def later(session: AsyncSession, actor: Actor, release_id: uuid.UUID, now: datetime) -> None:
    if await session.get(_r, release_id) is None:
        raise NotFound("There's no such release.")
    await session.execute(
        insert(_s).values(user_id=actor.user_id, release_id=release_id, later_count=1, last_shown_at=now)
        .on_conflict_do_update(index_elements=[_s.user_id, _s.release_id], set_={"later_count": _s.later_count + 1, "last_shown_at": now})
    )  # fmt: skip
    await session.commit()


async def record(session: AsyncSession, actor: Actor, body: ProgressBody, now: datetime) -> None:
    """Sent when a run ends, once the sandbox is gone: nothing is written while a simulation runs (spec 32.8)."""
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else, so this isn't saved.")
    session.add(_p(
        id=uuid.uuid4(), user_id=actor.user_id, simulation_id=body.simulation_id, simulation_version=body.simulation_version, mode=body.mode, started_at=body.started_at.replace(tzinfo=None),
        completed_at=now if body.completed else None, steps_completed=body.steps_completed, branches_tried=body.branches_tried, wrong_clicks=body.wrong_clicks,
    ))  # fmt: skip
    await session.commit()


async def outstanding_people(session: AsyncSession) -> list[UserRow]:
    """Everyone active, with what's required of them and what they've done."""
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    team = await _partner_team(session, users)
    marketers = await _marketing_team(session, users)
    releases = (await session.scalars(select(_r).where(_r.required.is_(True)))).all()
    done: dict[uuid.UUID, set[str]] = {}
    for row in (await session.execute(select(_p.user_id, _p.simulation_id).where(_p.completed_at.is_not(None)))).all():
        done.setdefault(row.user_id, set()).add(row.simulation_id)
    rows = []
    for user in users:
        personas = personas_of(role=user.role, email=user.email, partner=user.id in team, marketing=user.id in marketers)
        required = list(dict.fromkeys(simulation for release in releases for simulation in _mine(release, personas)))
        if not personas:
            continue
        theirs = done.get(user.id, set())
        rows.append(UserRow(user_id=user.id, name=user.name, role=user.role, completed=sorted(theirs), outstanding=[simulation for simulation in required if simulation not in theirs]))
    return rows


async def report(session: AsyncSession, actor: Actor) -> TrainingReport:
    if not actor.is_admin:
        raise Forbidden("Only an admin can see who's done their training.")
    people = await outstanding_people(session)
    progress = (await session.scalars(select(_p))).all()
    by_simulation: dict[str, dict[str, set[uuid.UUID]]] = {}
    wrong: dict[tuple[str, str], int] = {}
    for row in progress:
        counts = by_simulation.setdefault(row.simulation_id, {"started": set(), "completed": set()})
        counts["started"].add(row.user_id)
        if row.completed_at:
            counts["completed"].add(row.user_id)
        for step, clicks in (row.wrong_clicks or {}).items():
            wrong[(row.simulation_id, step)] = wrong.get((row.simulation_id, step), 0) + int(clicks)
    releases = (await session.scalars(select(_r).order_by(_r.released_at.desc()))).all()
    done_by_user = {row.user_id: set(row.completed) for row in people}
    release_rows = []
    users = {user.id: user for user in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(list(done_by_user))))).all()} if done_by_user else {}
    team = await _partner_team(session, list(users.values()))
    marketers = await _marketing_team(session, list(users.values()))

    def personas(user_id: uuid.UUID) -> set[str]:
        user = users[user_id]
        return personas_of(role=user.role, email=user.email, partner=user.id in team, marketing=user.id in marketers)

    for release in releases:
        affected = [person for person in people if person.user_id in users and _mine(release, personas(person.user_id))]
        finished = sum(1 for person in affected if set(_mine(release, personas(person.user_id))) <= done_by_user[person.user_id])
        release_rows.append(ReleaseRow(version=release.version, title=release.title, required=release.required, people=len(affected), done=finished))
    worst = sorted(wrong.items(), key=lambda item: -item[1])[:_SHOWN_WRONG_STEPS]
    return TrainingReport(
        users=people, simulations=[SimulationRow(simulation_id=name, started=len(counts["started"]), completed=len(counts["completed"])) for name, counts in sorted(by_simulation.items())], releases=release_rows,
        wrong_steps=[WrongStep(simulation_id=simulation, step=step, wrong_clicks=clicks) for (simulation, step), clicks in worst],
    )  # fmt: skip
