"""The bell rows the Demand gen work raises: who is told, in what words, where it opens, and when it is the same thing again.

A row is the bell and a row on My day (the inbox reads both from the same notification). One row per person per ``key``, however many times it is asked for, so a job that runs every morning never tells
the same person twice about the same thing. Nothing here sends an email or messages anyone outside the CRM."""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.platform.types import utc_now_naive


async def tell(session: AsyncSession, people: Iterable[uuid.UUID | None], *, kind: str, title: str, url: str, key: str, body: str | None = None, workspace: str = "marketing") -> int:
    """Tell each person once (per ``key``). ``kind`` is one of the kinds in gtm/modules/inbox/kinds.py; ``url`` is the item itself, never a list when it means one thing. Returns how many were told now (a person already told is not counted)."""
    n = NOTIFICATIONS.c
    now = utc_now_naive()
    told = 0
    for person in dict.fromkeys(p for p in people if p is not None):
        dedup = f"{key}:{person}"[:200]
        if await session.scalar(select(n.id).where(n.user_id == person, n.dedup_key == dedup).limit(1)):
            continue
        await session.execute(NOTIFICATIONS.insert().values(id=uuid.uuid4(), user_id=person, type=kind, title=title[:200], body=body, action_payload={"url": url}, dedup_key=dedup, workspace=workspace, created_at=now, updated_at=now))
        told += 1
    return told
