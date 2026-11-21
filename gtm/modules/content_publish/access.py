"""Who sees the Publish page and for which channels (Phase 1, track F). Everything is OFF until an admin names a channel and the people.

Which channels use it is the channel's own flag (mp_channel.new_flow, set on the Workflows channel page; off by default). Channels are matched through the registry (channel_types.entry_of), so a plan channel and a piece's typed channel name meet on the same registry row.
Who may open it: Raghav (marketing_admin) and admins always; Harika and Vinay when an admin names them in the existing Marketing content settings (`content_publish_new_flow` = {"people": [user ids]}; no table, no migration).
"""
from __future__ import annotations

import uuid

from gtm.modules.content import service
from gtm.modules.sourcing.settings import load as load_settings
from sqlalchemy import select

from gtm.modules.marketing_plan import channel_types
from gtm.modules.content_plan.access import people as plan_people
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.auth import Actor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

KEY = "content_publish_new_flow"


async def stored(session: DbSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


def may_see(actor: Actor, cfg: dict) -> bool:
    return actor.can("marketing_workspace") and (actor.can("marketing_admin") or str(actor.user_id) in set(cfg.get("people") or []))


async def may_open_pieces(session: DbSession, actor: Actor) -> bool:
    """The Pieces list and the piece page's door: the same people the Marketing menu shows Pieces to. Marketing admins (Raghav, the CEO), the named planner and researcher (Content > Plan and Research settings), and the people named for Publish."""
    named = await plan_people(session)
    return is_marketing_admin(actor) or actor.user_id in named["planners"] or actor.user_id in named["researchers"] or may_see(actor, await stored(session))


async def need_pieces_access(session: DbSession, actor: Actor) -> set[str]:
    service.require_marketing(actor)
    if not await may_open_pieces(session, actor):
        raise Forbidden("Pieces is not open to you yet.")
    return await on_channels(session)


async def on_channels(session: DbSession) -> set[str]:
    """The registry names of the channels whose new flow is on."""
    names = (await session.scalars(select(ChannelRecord.name).where(ChannelRecord.new_flow.is_(True)))).all()
    return {e.name for n in names if (e := channel_types.entry_of(n))}


async def need_access(session: DbSession, actor: Actor) -> set[str]:
    """The page's door: Marketing people who are Raghav's role or named; everyone else gets 403. Returns the channels on the new flow."""
    service.require_marketing(actor)
    if not may_see(actor, await stored(session)):
        raise Forbidden("Publish is not open to you yet.")
    return await on_channels(session)


def channel_on(on: set[str], channel: str | None) -> bool:
    entry = channel_types.entry_of(channel)
    return entry is not None and entry.name in on


def parse_people(ids: list[uuid.UUID]) -> list[str]:
    return sorted({str(i) for i in ids})
