"""One pass over the post store, every minute: look each new post up in the CRM, then send the next batch to the Intent Tracking Agent (spec 47.2)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio
from gtm.modules.linkedin_watch import classify, digest, match, profile_finder, route, signals_run
from gtm.modules.linkedin_watch.models import PostRecord

_MATCHED_AT_A_TIME = 200


async def run(session: AsyncSession, now: datetime, studio: Studio | None = None) -> dict[str, int]:
    new = list((await session.scalars(select(PostRecord).where(PostRecord.crm_matched_at.is_(None)).order_by(PostRecord.first_seen_at).limit(_MATCHED_AT_A_TIME))).all())
    matched = await match.match_posts(session, new, now)
    await session.commit()
    sent = await classify.send_due(session, now, studio)
    await session.commit()
    routed = await route.route_new(session, now)
    await session.commit()
    sourced = await signals_run.send_due(session, now, studio)
    await session.commit()
    profiles = await profile_finder.run(session, now)
    await session.commit()
    digests = 0
    if await digest.due(session, now):
        digests = 1 if await digest.send(session, now) is not None else 0
        await session.commit()
    return {"matched": matched, "classify_sent": sent, "sourcing_sent": sourced, "digests": digests, "profiles_found": profiles, **routed}
