"""A website page going live: its marketing asset, its tracked link, and the Search Console / GA4 rows that find it by address (A3-3).

Mark as posted (``posting.apply_posted``) already makes the asset and writes the live address on it. This adds the two things around it:
- Before it: if an asset already has this address once tidied (an imported live article, A3-4, or an earlier asset), the page takes that asset instead of making a second one. The weekly Google sync matches on the tidied address
  (``google_sync.matcher``), and two assets with one address would match neither; a second asset would also make the live answer fail ("Another asset already has this address").
- After it: the asset's four utm values are written once (so the link stays the same if its title or kind changes later), and the piece's history shows the tracked link, once.
Idempotent, additive and quiet: nothing is sent, and a problem here never stops a page going live.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import service
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.marketing_assets import links
from gtm.modules.marketing_assets.metrics_parse import normalise_url
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
LINK_EVENT = "tracked_link"
ADOPTED_EVENT = "asset_matched"


async def asset_at(session: AsyncSession, address: str) -> tuple[AssetRecord | None, bool]:
    """(the asset with this address once tidied, whether more than one has it). More than one: none is taken, as the sync would not match either."""
    key = normalise_url(address)
    if key is None:
        return None, False
    found = [a for a in (await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None)))).all() if normalise_url(a.url) == key]
    return (found[0], False) if len(found) == 1 else (None, len(found) > 1)


async def before_posted(session: AsyncSession, piece, live_url: str) -> None:
    """A piece with no asset yet takes the one that already has its live address. Does not commit."""
    if piece.asset_id is not None:
        return
    try:
        asset, ambiguous = await asset_at(session, live_url)
        if asset is not None:
            piece.asset_id = asset.id
            session.add(PieceEvent(id=uuid.uuid4(), piece_id=piece.id, kind=ADOPTED_EVENT, by_id=None, body=asset.asset_key, created_at=utc_now_naive()))
        elif ambiguous:
            piece.publish_note = "More than one asset has this address once tidied, so the numbers can't be matched until that is fixed."
    except Exception:  # noqa: BLE001 - this never stops a page going live
        logger.exception("Matching the live address to an asset failed; the page goes live as before")


async def after_posted(session: AsyncSession, piece) -> str | None:
    """Write the asset's utm values once and note its tracked link on the piece, once. Returns the link (None when there is no asset or address). Does not commit."""
    if piece.asset_id is None:
        return None
    try:
        asset = await session.get(AssetRecord, piece.asset_id)
        if asset is None:
            return None
        values = links.defaults_for(asset)
        for key, value in values.items():
            if not getattr(asset, key):
                setattr(asset, key, value)
        link, _ = links.tracked_link(asset)
        if link is None:
            return None
        seen = await session.scalar(select(PieceEvent.id).where(PieceEvent.piece_id == piece.id, PieceEvent.kind == LINK_EVENT).limit(1))
        if seen is None:
            session.add(PieceEvent(id=uuid.uuid4(), piece_id=piece.id, kind=LINK_EVENT, by_id=None, body=link, created_at=utc_now_naive()))
            piece.updated_at = utc_now_naive()
        return link
    except Exception:  # noqa: BLE001 - this never stops a page going live
        logger.exception("Making the tracked link failed; the page is live and posted as before")
        return None
