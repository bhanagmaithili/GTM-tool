"""The competitor claims the Brief agent, every Creator and the Checker receive for a run: approved, unexpired claims about the competitor the run's words name (or the claims its piece links), else all of them
(newest first, at most 40). Expired claims go separately so the Checker can flag a statement that matches one. Reads only: nothing is sent or changed."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import anonymise
from gtm.modules.competitor_claims import service
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Claim
from gtm.modules.competitor_claims.schemas import SOURCE_LINK

CAP = 40
NO_MATCH = "no competitor claim matched: all approved claims sent"
LINKED_UNUSABLE = "the claims this piece links are not usable now (expired, retired or not approved): none sent"


@dataclass
class BriefClaims:
    claims: list[dict] = field(default_factory=list)  # approved and unexpired: what may be said
    expired: list[dict] = field(default_factory=list)  # approved once, past their end date: a statement that matches one is flagged EXPIRED
    truncated: bool = False
    note: str | None = None  # said in the run's note when every claim was sent because none matched


def _item(claim: Claim) -> dict:
    link = claim.source_url if claim.source_url and SOURCE_LINK.match(claim.source_url.strip()) else None  # only web links go to Studio
    return {"id": str(claim.id), "competitor": claim.competitor, "claim": claim.claim, "source_url": link, "expires_on": claim.expires_on.isoformat()}


async def for_brief(session: AsyncSession, words: str, linked: Iterable[uuid.UUID] = (), cap: int = CAP) -> BriefClaims:
    """``words`` is what the run says (theme, notes, title); ``linked`` the claims the piece links. Linked claims win, then the competitor the words name, then all usable ones."""
    rows = (await session.scalars(select(Claim).where(Claim.status == "approved").order_by(Claim.updated_at.desc(), Claim.id))).all()
    live = [c for c in rows if service.usable(c)]
    expired = [_item(c) for c in rows if service.effective(c) == "expired"][:cap]
    wanted = {uuid.UUID(str(i)) for i in linked}
    note = None
    if wanted:  # the piece names its claims: only those, even when none is usable now (never another competitor's)
        chosen = [c for c in live if c.id in wanted]
        if not chosen:
            note = LINKED_UNUSABLE
    else:
        chosen = [c for c in live if anonymise.mentions(words, anonymise.names_for(c.competitor))]
        if not chosen and live:
            chosen, note = live, NO_MATCH
    return BriefClaims(claims=[_item(c) for c in chosen[:cap]], expired=expired, truncated=len(chosen) > cap, note=note)
