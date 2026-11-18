"""One reading of a program text, wherever a sequence or piece names its program (18 Nov, found on production).

Sequences, pieces and tasks say 'A Be found' (the picklist's letter + label), while the motion row's program_value is its key ('be-found'). A plain equality found nothing, so the daily runner never saw the channel
('Pillar pages (5)') and made a run with no theme. ``canon`` maps a motion's program value, key, name or '<letter> <name>' to the motion's program value, ignoring case and punctuation; any other text stays as it is.
``channel_key`` is the channel name with case, spacing and punctuation ignored.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import MotionRecord

_TRAILING = re.compile(r"\s*\([^()]*\)\s*$")


def _norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def channel_key(name: str | None, *, loose: bool = False) -> str:
    """The name as a comparable key; ``loose`` also drops a trailing count or note such as '(5)' or '(5 new)'."""
    value = (name or "").strip()
    while loose and (stripped := _TRAILING.sub("", value)) != value:
        value = stripped
    return _norm(value)


async def canon(session: AsyncSession) -> Callable[[str | None], str]:
    alias: dict[str, str] = {}
    for m in (await session.scalars(select(MotionRecord))).all():
        value = m.program_value or m.key
        for text in (m.program_value, m.key, m.name, f"{m.letter or ''} {m.name}"):
            if _norm(text):
                alias.setdefault(_norm(text), value)
    return lambda program: alias.get(_norm(program), (program or "").strip())
