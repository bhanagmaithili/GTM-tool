"""Which slots ask for a rival and research about them in their brief: comparison pages only (the channel's piece kind, or a channel named for it)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag
from gtm.modules.content_sequences import slot_competitor
from gtm.modules.marketing_plan import channel_template


async def annotate(session: AsyncSession, items: list[Any]) -> None:
    cache: dict[str, bool] = {}
    for item in items:
        key = flag.norm(item.channel)
        if key not in cache:
            row = await flag.channel_of(session, item.channel)
            template = channel_template.template_of(row.setup) if row is not None else None
            cache[key] = (template is not None and template.piece_kind == "comparison_page") or slot_competitor.applies(item.channel)
        item.needs_competitor = cache[key]
