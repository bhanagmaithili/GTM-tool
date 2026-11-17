"""What the Standard strip, the build gates and the chain column all read: loaded once per page read and shared, instead of three times.

standard.attach starts every page read (the two call sites in service.py) and resets the memo; the others reuse it. Used on its own (a test calling gates.attach directly) a loader simply runs.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains
from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.modules.marketing_plan import items as items_mod
from gtm.modules.marketing_plan.models import MotionRecord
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
    """One key for a (program, channel) however each table wrote it: content sequences, pieces and action items say "A Be found" where the motion's program value is "be-found".

    A program text that is a motion's program value, key, name, or "<letter> <name>" maps to that motion's program value (case and punctuation ignored); any other text stays as it is.
    The channel is compared with case and spacing ignored.
    """
    alias: dict[str, str] = {}
    for m in await motions(session):
        canon = m.program_value or m.key
        for text_ in (m.program_value, m.key, m.name, f"{m.letter} {m.name}"):
            if _norm(text_):
                alias.setdefault(_norm(text_), canon)
    return lambda program, channel: (alias.get(_norm(program), program or ""), _norm(channel))


async def sequences(session: AsyncSession) -> list[ContentSequenceRecord]:
    return await memo(session, "sequences", lambda s: _all(s.scalars(select(ContentSequenceRecord))))


async def items(session: AsyncSession) -> list[items_mod.Item]:
    return await memo(session, "items", items_mod.read)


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
