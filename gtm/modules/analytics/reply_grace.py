"""A reply a deal opened just after (S-1.2, Rakesh 21 Nov): shown as worked at the reply, in the response tiles ONLY.

Basware wrote back 14 Nov 13:36 and the deal was made at 13:38: it is deal correspondence, not a response to outreach. Emails sent, dials, touches and the SDR pay gate keep
their own condition (``lifecycle.not_outreach_off``, judged as of the touch) and do not move; this only leaves such a reply out of the replies and responded counts and lists, and it does so in
the Activity pass (``reach``), which Quota and the pay gate's touches also read only for sends and dials.
"""
from __future__ import annotations

import datetime as dt
import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import lifecycle
from gtm.modules.analytics.tables import deals
from gtm.platform import workspace

REPLY_GRACE = dt.timedelta(hours=6)  # a deal that reached a worked stage within this long after the reply makes it correspondence


class Opened:
    def __init__(self, moves: dict[uuid.UUID, list[dt.datetime]]):
        self.moves = moves

    def after(self, company: uuid.UUID | None, reply_at: dt.datetime) -> bool:
        """Whether a deal at this account reached a worked stage within the grace after the reply."""
        return bool(company) and any(reply_at < moved <= reply_at + REPLY_GRACE for moved in self.moves.get(company, ()))  # type: ignore[arg-type]


async def load(session: AsyncSession, start: dt.datetime, end: dt.datetime) -> Opened:
    """When each account's deals reached a worked stage in [start, end + grace], for the workspace the request is in (Partnerships' own stages when it is)."""
    in_stage = lifecycle._rule()[2]
    h = lifecycle._history
    rows = (await session.execute(
        select(deals.c.company_id, h.c.changed_at)
        .select_from(h.join(deals, deals.c.id == h.c.deal_id))
        .where(deals.c.company_id.is_not(None), deals.c.deleted_at.is_(None), h.c.changed_at > start, h.c.changed_at <= end + REPLY_GRACE, in_stage(h.c.to_stage))
    )).all()  # fmt: skip
    moves: dict[uuid.UUID, list[dt.datetime]] = defaultdict(list)
    for company, moved in rows:
        moves[company].append(moved)
    return Opened(moves)


def active() -> bool:
    """Sales only: Partnerships keeps its own rule untouched."""
    return workspace.current() == workspace.SALES
