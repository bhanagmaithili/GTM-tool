"""My day as the one to-do list for the backlog: ONE grouped task per channel per kind of action, each a link to where the work is done (nobody acts inside My day).

Three kinds, all PLANNING items: ``review`` ("Review N new ideas · <Channel>", the owner, To review), ``theme`` ("<Channel> needs a theme", the owner, when no idea is Up next and the next run
is near) and ``approve`` ("Approve N accepted ideas · <Channel>", the approval step's approver, only while that step is on). A row is made when its condition starts, its count is kept current
by ``refresh`` (called from the backlog's own actions and by a daily sweep) and it closes (dismissed) by itself when the condition ends.

OFF by default (``backlog_todo.on`` in the Marketing settings blob, no migration): switched off, nothing here makes, changes or closes a task. Only tasks are made: nothing is sent, posted or
asked of Studio from this file (the guarded auto-ask is todo_suggest.py). One open task per (kind, channel) is the rule; the first sweep is capped and only channels a person owns get an item
(a channel with nobody behind it gets just the owner-less "Needs a person" item for its ideas to review). The owner's count leaves out ideas waiting for the approver.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_backlog import approval, ordering
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan import roles as plan_roles
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
KEY = "backlog_todo"  # in the Marketing settings blob: {"on": bool}
SOURCE = "backlog_todo"
KINDS = ("review", "theme", "approve")
NEAR_DAYS = 7  # "the next run is near": its theme is due within this many days
PASS_CAP = 25  # most new items one sweep (or one run of the hooks) may make: the first sweep can never flood My day
RECENT_DONE = timedelta(days=1)  # an item a person ticked off is not made again for the same condition within a day
OPEN = ("open", "needs_approval")


def system_key(kind: str, channel_id: uuid.UUID) -> str:
    return f"{SOURCE}:{kind}:{channel_id}"


def link(channel_id: uuid.UUID, tab: str = "to_review") -> str:
    """Where the item opens: the channel's Backlog on that tab (the same link works when viewing as someone, and for a reader who only reads)."""
    return f"/marketing/backlog?channel={channel_id}&tab={tab}"


async def switch_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(KEY, {}).get("on"))


async def set_on(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"on": on}}


@dataclass
class Want:
    title: str
    who: uuid.UUID | None
    tab: str
    description: str


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


async def _active(session: AsyncSession, user_id: uuid.UUID | None) -> uuid.UUID | None:
    user = await session.get(UserRecord, user_id) if user_id else None
    return user.id if user is not None and user.is_active else None


async def owner_of(session: AsyncSession, channel: ChannelRecord) -> uuid.UUID | None:
    """The person on the channel's row, else whoever holds its role. Never guessed from words."""
    return await _active(session, channel.owner_user_id or await plan_roles.resolve(session, channel.owner_role))


async def _counts(session: AsyncSession, channel_id: uuid.UUID) -> tuple[int, int, int]:
    """(to review for the owner, waiting for the approver, Up next)."""
    rows = (await session.execute(select(Item.status, Item.awaiting_approval, func.count()).where(Item.channel_id == channel_id, Item.status.in_(("suggested", "accepted"))).group_by(Item.status, Item.awaiting_approval))).all()
    n = {(s, bool(a)): c for s, a, c in rows}
    return n.get(("suggested", False), 0), n.get(("suggested", True), 0), n.get(("accepted", False), 0)


async def needs_theme(session: AsyncSession, channel: ChannelRecord, now: datetime, up_next: int) -> bool:
    """Nothing Up next and the next run's theme is due within NEAR_DAYS (or already late)."""
    if up_next:
        return False
    run = await ordering._next_run(session, channel, None)  # noqa: SLF001
    return bool(run and run.needs_theme_by and run.needs_theme_by <= (now + timedelta(days=NEAR_DAYS)).date())


async def eligible(session: AsyncSession, channel: ChannelRecord) -> bool:
    return channel.points_to_motion is None and channel.state != "parked"


async def wants(session: AsyncSession, channel: ChannelRecord, now: datetime) -> dict[str, Want]:
    """What should be on My day for this channel right now (empty for a channel that is parked or only points at another motion)."""
    if not await eligible(session, channel):
        return {}
    review, waiting, up_next = await _counts(session, channel.id)
    owner, out = await owner_of(session, channel), {}
    if review:
        out["review"] = Want(f"Review {_plural(review, 'new idea')} · {channel.name}", owner, "to_review", "Open the channel's To review tab to accept, edit or reject. Nothing is sent from here.")
    if owner and await needs_theme(session, channel, now, up_next):
        out["theme"] = Want(f"{channel.name} needs a theme", owner, "to_review", "Nothing is up next and the next run is close. Accept an idea in To review, or add your own. Nothing is sent from here.")
    if waiting and (await approval.stored(session)).get("on"):
        out["approve"] = Want(f"Approve {_plural(waiting, 'accepted idea')} · {channel.name}", await _active(session, await approval.approver_of(session)), "to_review",
                              "These ideas wait in To review for the approval step. Approve or decline them there. Nothing is sent from here.")
    return out


async def _open_row(session: AsyncSession, key: str):  # noqa: ANN202
    return (await session.execute(select(tasks.c.id, tasks.c.title, tasks.c.assigned_to_id).where(tasks.c.system_key == key, tasks.c.status.in_(OPEN)).limit(1))).first()


async def _insert(session: AsyncSession, channel: ChannelRecord, kind: str, want: Want, now: datetime) -> None:
    motion = await session.get(MotionRecord, channel.motion_id)
    program = (motion.program_value or motion.key) if motion else None
    payload = {"kind": kind, "channel_id": str(channel.id), "tab": want.tab, "link": link(channel.id, want.tab), "source": SOURCE}
    if want.who is None:
        payload = {**payload, "program": program, "channel": channel.name, "owner_role": "to_assign"}  # the Control panel's "Needs a person" queue reads this
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=want.title[:500], description=want.description, status="open", priority="medium", source=SOURCE,
        system_key=system_key(kind, channel.id), source_kind=SOURCE, source_id=f"{kind}:{channel.id}", due_at=now, assigned_to_id=want.who, program=program, channel=channel.name,
        created_at=now, updated_at=now, action_payload=payload, workspace=workspace.MARKETING))  # fmt: skip


async def _recently_done(session: AsyncSession, key: str, now: datetime) -> bool:
    return await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key, tasks.c.status == "completed", tasks.c.updated_at >= now - RECENT_DONE).limit(1)) is not None


async def apply(session: AsyncSession, channel: ChannelRecord, kind: str, want: Want | None, now: datetime, budget: list[int]) -> str:
    """Make, update or close the one item. Returns what happened: made, updated, closed, same, capped or skipped."""
    key = system_key(kind, channel.id)
    row = await _open_row(session, key)
    if want is None:
        if row is None:
            return "same"
        await session.execute(update(tasks).where(tasks.c.id == row.id).values(status="dismissed", completed_at=now, updated_at=now))
        return "closed"
    if row is not None:
        if row.title == want.title and row.assigned_to_id == want.who:
            return "same"
        await session.execute(update(tasks).where(tasks.c.id == row.id).values(title=want.title[:500], assigned_to_id=want.who, updated_at=now))
        return "updated"
    if await _recently_done(session, key, now):
        return "skipped"
    if budget[0] <= 0:
        return "capped"
    budget[0] -= 1
    await _insert(session, channel, kind, want, now)
    return "made"


async def refresh(session: AsyncSession, channel_id: uuid.UUID, now: datetime, budget: list[int] | None = None) -> dict[str, int]:
    """Recompute one channel's items (idempotent). Does nothing while the switch is off. The caller commits."""
    if not await switch_on(session):
        return {}
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        return {}
    budget = budget if budget is not None else [PASS_CAP]
    wanted, done = await wants(session, channel, now), {}
    for kind in KINDS:
        result = await apply(session, channel, kind, wanted.get(kind), now, budget)
        done[result] = done.get(result, 0) + 1
    return done


async def safe_refresh(session: AsyncSession, channel_id: uuid.UUID, now: datetime) -> None:
    """The hooks' call: refresh one channel inside a savepoint, so a failure here can never undo or block the idea change that triggered it."""
    try:
        async with session.begin_nested():
            await refresh(session, channel_id, now)
    except Exception:  # noqa: BLE001
        log.exception("backlog todo refresh failed")


async def sweep(session: AsyncSession, now: datetime) -> dict[str, int]:
    """The daily pass (fixes any drift a missed hook left, and raises the time-based "needs a theme"): every channel, at most PASS_CAP new items, and the counts are logged."""
    if not await switch_on(session):
        return {}
    budget, total = [PASS_CAP], {}
    for channel in (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all():
        async with session.begin_nested():
            for result, n in (await refresh(session, channel.id, now, budget)).items():
                total[result] = total.get(result, 0) + n
    log.info("backlog todo sweep: %s", {k: v for k, v in total.items() if k != "same"})
    return total
