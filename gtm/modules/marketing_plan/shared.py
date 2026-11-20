"""What the Standard strip, the build gates and the chain column all read: loaded once per page read and shared, instead of three times.

standard.attach starts every page read (the two call sites in service.py) and resets the memo; the others reuse it. Used on its own (a test calling gates.attach directly) a loader simply runs.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, queues
from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.modules.marketing_plan import items as items_mod
from gtm.modules.marketing_plan import program_match
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.identity import UserRecord

_SCHEMA: dict[str, bool] = {}  # information_schema answers: a table or column does not appear or vanish while the process runs


def reset(session: AsyncSession) -> None:
    session.info["mp_memo"] = {}


async def memo(session: AsyncSession, name: str, loader: Callable[[AsyncSession], Awaitable[Any]]) -> Any:
    cache = session.info.setdefault("mp_memo", {})
    if name not in cache:
        cache[name] = await loader(session)
    return cache[name]


async def has_column(session: AsyncSession, table_name: str, column_name: str) -> bool:
    key = f"{table_name}.{column_name}"
    if not _SCHEMA.get(key):  # only a yes is remembered: a column that lands later is found on the next read
        _SCHEMA[key] = bool(await session.scalar(text("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c)"), {"t": table_name, "c": column_name}))
    return _SCHEMA[key]


async def motions(session: AsyncSession) -> list[MotionRecord]:
    return await memo(session, "motions", lambda s: _all(s.scalars(select(MotionRecord))))


def _norm(text_: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text_ or "").lower()).strip()


async def keyer(session: AsyncSession) -> Callable[[str | None, str | None], tuple[str, str]]:
    """One key for a (program, channel) however each table wrote it, the same way the grid finds records (program_match.channel_key, loose).

    The channel is compared loosely: case, spacing and a trailing note such as '(5)' or '(G2, Capterra, Gartner)' are ignored. The program is used ONLY to tell apart two channels of different motions that
    share a name; for every other channel it is ignored, so a record with a blank program, or one filed as "A Be found", still finds its channel.
    """
    alias: dict[str, str] = {}
    for m in await motions(session):
        canon = m.program_value or m.key
        for text_ in (m.program_value, m.key, m.name, f"{m.letter} {m.name}"):
            if _norm(text_):
                alias.setdefault(_norm(text_), canon)
    seen: dict[str, set[str]] = {}
    for motion_id, name in (await session.execute(select(ChannelRecord.motion_id, ChannelRecord.name))).all():
        seen.setdefault(program_match.channel_key(name, loose=True), set()).add(str(motion_id))
    shared_names = {k for k, ids in seen.items() if len(ids) > 1}
    def key(program: str | None, channel: str | None) -> tuple[str, str]:
        name = program_match.channel_key(channel, loose=True)
        if not name:  # no channel given: the caller wants the motion's program value
            return (alias.get(_norm(program), program or ""), "")
        return (alias.get(_norm(program), program or ""), name) if name in shared_names else ("", name)
    return key


async def _sequences(session: AsyncSession) -> list[ContentSequenceRecord]:
    """Every content sequence except a test one (by its name, the rule a test piece's title follows)."""
    return [s for s in await _all(session.scalars(select(ContentSequenceRecord))) if not queues.is_test_title(s.name)]


async def _items(session: AsyncSession) -> list[items_mod.Item]:
    return [i for i in await items_mod.read(session) if not queues.is_test_title(i.title)]  # a test task is never counted (the rule My day uses)


async def sequences(session: AsyncSession) -> list[ContentSequenceRecord]:
    return await memo(session, "sequences", _sequences)


async def items(session: AsyncSession) -> list[items_mod.Item]:
    return await memo(session, "items", _items)


async def chain_state(session: AsyncSession) -> tuple[dict, dict]:
    """The stored chains per kind, and the role holders who are still active (a holder who has left is empty, as in the Needs a person queue)."""
    async def load(s: AsyncSession) -> tuple[dict, dict]:
        chain_of, held = await chains.view(s), await chains.holders_view(s)
        if held:
            active = set((await s.scalars(select(UserRecord.id).where(UserRecord.id.in_([p.id for p in held.values()]), UserRecord.is_active.is_(True)))).all())
            held = {role: p for role, p in held.items() if p.id in active}
        return chain_of, held
    return await memo(session, "chains", load)


async def _all(result):
    return list((await result).all())
