"""Who sees the Publish page and for which channels (Phase 1, track F). Everything is OFF until an admin names a channel and the people.

Which channels use it is the channel's own flag (mp_channel.new_flow, set on the Workflows channel page; off by default). Channels are matched through the registry (channel_types.entry_of), so a plan channel and a piece's typed channel name meet on the same registry row.
Who may open it: Raghav (marketing_admin) and admins always; Harika and Vinay when an admin names them in the existing Marketing content settings (`content_publish_new_flow` = {"people": [user ids]}; no table, no migration).
"""
from __future__ import annotations

import uuid

from gtm.modules.content import queues, service
from gtm.modules.sourcing.settings import load as load_settings
from sqlalchemy import select

from gtm.modules.marketing_plan import channel_types
from gtm.modules.content_plan.access import may_open_content as plan_may_open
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
    """The Pieces list and the piece page's door (READ only): anyone who sees the Marketing menu. What a person can do on a piece still follows its own checks."""
    return plan_may_open(actor)


async def need_pieces_access(session: DbSession, actor: Actor) -> set[str]:
    service.require_marketing(actor)
    if not await may_open_pieces(session, actor):
        raise Forbidden("Pieces is not open to you yet.")
    return await on_channels(session)


async def on_channels(session: DbSession) -> set[str]:
    """The registry names of the channels whose new flow is on."""
    names = (await session.scalars(select(ChannelRecord.name).where(ChannelRecord.new_flow.is_(True)))).all()
    return {e.name for n in names if (e := channel_types.entry_of(n))}


async def need_read_access(session: DbSession, actor: Actor) -> set[str]:
    """The Publish page's door for READING it: anyone who sees the Marketing menu. Every write on it keeps need_access."""
    service.require_marketing(actor)
    if not plan_may_open(actor):
        raise Forbidden("Publish is for the Marketing team.")
    return await on_channels(session)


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


MARK_REFUSAL = "Only its author, the channel's owner, the person on its Publish step, or an admin can mark it as posted."


async def need_mark_posted(session: DbSession, actor: Actor, piece) -> None:  # noqa: ANN001
    """Mark as posted, per piece: an admin, its author, the channel's owner (new flow), or the person on THIS piece's Publish step (queues.publisher_of). A person on another channel is refused."""
    owners, _ = await service.step_people(session, piece)
    if not (service.may_edit(actor, piece, owners) or (actor.user_id is not None and actor.user_id == await queues.publisher_of(session, piece))):
        raise Forbidden(MARK_REFUSAL)
