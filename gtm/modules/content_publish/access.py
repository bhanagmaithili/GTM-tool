"""Who sees the Publish page and for which channels (Phase 1, track F). Everything is OFF until an admin names a channel and the people.

Until the channel setup page (track A) owns the per-channel "new flow" flag, the flag and the people list live in the existing Marketing content settings (no table, no migration):
`content_publish_new_flow` = {"channels": [channel names], "people": [user ids]}. Raghav (marketing_admin) and admins always pass; Harika and Vinay pass when named.
"""
from __future__ import annotations

import uuid

from gtm.modules.content import service
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

KEY = "content_publish_new_flow"


async def stored(session: DbSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


def may_see(actor: Actor, cfg: dict) -> bool:
    return actor.can("marketing_workspace") and (actor.can("marketing_admin") or str(actor.user_id) in set(cfg.get("people") or []))


async def need_access(session: DbSession, actor: Actor) -> dict:
    """The page's door: Marketing people who are Raghav's role or named; everyone else gets 403."""
    service.require_marketing(actor)
    cfg = await stored(session)
    if not may_see(actor, cfg):
        raise Forbidden("Publish is not open to you yet.")
    return cfg


def channel_on(cfg: dict, channel: str | None) -> bool:
    return (channel or "").strip().lower() in {str(c).strip().lower() for c in cfg.get("channels") or []}


def parse_people(ids: list[uuid.UUID]) -> list[str]:
    return sorted({str(i) for i in ids})
