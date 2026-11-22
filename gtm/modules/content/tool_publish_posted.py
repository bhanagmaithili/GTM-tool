"""Mark as posted, done by a tool publish: the address the tool gave lands on the piece's marketing asset, exactly as the Mark as posted button does it.

Kept beside the button's own code for now (the website publish branch moves that code into `posting.apply_posted`; once both are on main this file calls it and its body goes).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets import service as assets
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.errors import Unprocessable


async def with_address(session: AsyncSession, piece: Piece, address: str, by_id: uuid.UUID | None, now: datetime) -> None:
    from gtm.modules.content import posting

    if (shared := getattr(posting, "apply_posted", None)) is not None:  # the website publish branch's shared helper, when it is on this build
        await shared(session, by_id, piece, address)
        return
    url = address.strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable("The tool gave no usable address for the post.")
    asset = await session.get(AssetRecord, piece.asset_id) if piece.asset_id else None
    if asset is None:
        key = await assets._unique_key(session, assets.slug(piece.title) or "piece")
        asset = AssetRecord(id=uuid.uuid4(), asset_key=key, title=piece.title[:300], kind=posting.ASSET_KIND.get(piece.kind, "other"), channel=piece.channel, program=piece.program,
                            author_id=piece.author_id, owner_id=piece.owner_id, created_by_id=by_id)  # fmt: skip
        session.add(asset)
    asset.url = await assets._check_url(session, url, asset.id)
    asset.status, asset.posted_at = "posted", asset.posted_at or now
    await session.flush()
    piece.status, piece.posted_url, piece.posted_at, piece.asset_id, piece.owner_id = "posted", url, now, asset.id, None
    from gtm.modules.content import bell

    await bell.clear_make_live(session, piece)  # the publisher's 'make it live' alert closes now
    session.add(Event(piece_id=piece.id, kind="posted", by_id=by_id, body=url, created_at=now))
    piece.updated_at = now
