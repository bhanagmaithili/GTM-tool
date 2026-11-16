"""The optional, read-only link from a Campaign action item to an outreach campaign (a row of ``sequences``) or a marketing run (``content_sequences``).

There is no marketing campaign table. The link is a ref ("sequence:<id>" or "content_sequence:<id>") kept in the item's payload; nothing here writes to either table.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentSequenceRecord
from gtm.modules.sequences.models import SequenceRecord
from gtm.platform.errors import Unprocessable

MARKETING_SEES = ("sales",)
KINDS = {"sequence": (SequenceRecord, "Outreach campaign"), "content_sequence": (ContentSequenceRecord, "Marketing run")}


def parse(ref: str) -> tuple[str, uuid.UUID]:
    kind, _, raw = ref.partition(":")
    try:
        return kind, uuid.UUID(raw)
    except ValueError:
        raise Unprocessable("Pick a campaign from the list.") from None


async def options(session: AsyncSession) -> list[dict]:
    out = []
    for kind, (model, label) in KINDS.items():
        query = select(model.id, model.name).order_by(model.name)
        if hasattr(model, "archived_at"):
            query = query.where(model.archived_at.is_(None))
        if hasattr(model, "workspace"):
            query = query.where(model.workspace.in_(MARKETING_SEES))  # Sales-side campaigns only: Partnerships ones never show here
        out += [{"ref": f"{kind}:{i}", "kind": kind, "kind_label": label, "name": n} for i, n in (await session.execute(query)).all()]
    return out


async def names(session: AsyncSession, refs: set[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for ref in refs:
        try:
            kind, rid = parse(ref)
        except Unprocessable:
            continue
        if kind in KINDS:
            name = await session.scalar(select(KINDS[kind][0].name).where(KINDS[kind][0].id == rid))
            if name:
                found[ref] = f"{KINDS[kind][1]}: {name}"
    return found


async def check(session: AsyncSession, ref: str | None) -> str | None:
    """A blank ref clears the link; anything else must be a campaign or run that exists."""
    if not ref:
        return None
    kind, rid = parse(ref)
    if kind not in KINDS:
        raise Unprocessable("Pick a campaign from the list.")
    model = KINDS[kind][0]
    query = select(model.id).where(model.id == rid)
    if hasattr(model, "workspace"):
        query = query.where(model.workspace.in_(MARKETING_SEES))  # a hand-made call cannot link a Partnerships sequence either
    if await session.scalar(query) is None:
        raise Unprocessable("Pick a campaign from the list.")
    return f"{kind}:{rid}"
