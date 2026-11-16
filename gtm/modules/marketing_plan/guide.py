"""How it feeds as editable data. A block reads from guide.json until an admin edits it; "Who owns what" also carries live counts from the plan."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import items as items_mod, trail
from gtm.modules.marketing_plan.guide_schemas import Guide, GuideBlock
from gtm.modules.marketing_plan.models import ChannelRecord, GuideRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

DEFAULTS = json.loads((Path(__file__).resolve().parent / "guide.json").read_text())  # inside the package, so it ships in the image
BLOCKS = {
    "cycle": ("The cycle", None, ["Step", "What happens"]),
    "kinds": ("Which page each kind of work runs on", "Anything marked Needs build is a gap between the plan and what the CRM can do today. An admin keeps the In the CRM today column current.", ["Kind of work in the plan", "Where the owner does it", "In the CRM today", "What flows back to this panel"]),
    "split": ("What runs in Beacon Studio and what runs in the CRM", "Anything that reads, researches, judges, drafts or audits runs in Studio. The CRM holds the plan, the records, the queues, the approvals, the schedule and the results.", ["Piece", "Beacon Studio", "CRM"]),
    "owns": ("Who owns what", None, ["Person", "Owns", "Works from"]),
}


async def _live(session: AsyncSession) -> dict[str, str]:
    """For each active person, how many channels they own and how many action items they have open, keyed by their first name."""
    channels = dict((await session.execute(select(ChannelRecord.owner_user_id, func.count()).where(ChannelRecord.owner_user_id.is_not(None)).group_by(ChannelRecord.owner_user_id))).all())
    open_items: dict[uuid.UUID, int] = {}
    for i in await items_mod.read(session):
        if i.owner_id and not i.completed:
            open_items[i.owner_id] = open_items.get(i.owner_id, 0) + 1
    out: dict[str, str] = {}
    for u in (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all():
        n, m = channels.get(u.id, 0), open_items.get(u.id, 0)
        if n or m:
            out[u.name.split()[0]] = f"{n} {'channel' if n == 1 else 'channels'}, {m} open action {'item' if m == 1 else 'items'}"
    return out


async def read(session: AsyncSession) -> Guide:
    stored = {g.block: g for g in (await session.scalars(select(GuideRecord))).all()}
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}
    blocks = []
    for key, (title, note, heads) in BLOCKS.items():
        row = stored.get(key)
        blocks.append(GuideBlock(key=key, title=title, note=note, heads=heads, rows=row.rows if row else DEFAULTS[key], edited=row is not None,
                                 updated_by=people.get(row.updated_by_id) if row and row.updated_by_id else None, updated_at=row.updated_at if row else None))
    return Guide(blocks=blocks, live=await _live(session))


async def write(session: AsyncSession, actor_id: uuid.UUID, block: str, rows: list[list[str]]) -> Guide:
    if block not in BLOCKS:
        raise NotFound("That block isn't on the How it feeds tab.")
    width = len(BLOCKS[block][2])
    cleaned = [[c.strip() for c in r] for r in rows]
    if any(len(r) != width for r in cleaned):
        raise Unprocessable(f"Every row needs {width} cells.")
    if any(not r[0] or any(len(c) > 600 for c in r) for r in cleaned):
        raise Unprocessable("The first cell of a row can't be empty, and no cell is longer than 600 characters.")
    row = await session.scalar(select(GuideRecord).where(GuideRecord.block == block))
    if row is None:
        row = GuideRecord(block=block, rows=[])
        session.add(row)
    row.rows, row.updated_by_id, row.updated_at = cleaned, actor_id, utc_now_naive()
    await session.commit()
    return await read(session)
