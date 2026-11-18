"""Lead feeds: set up in Marketing > Control panel > Lead feeds (marketing admins), and the endpoint a feed's sender posts its rows to (with the feed's key)."""
from __future__ import annotations

import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from gtm.modules.intake import feed_script, feeds, keys
from gtm.modules.intake.feed_schemas import Feed, FeedBody, FeedChange, FeedList, RowsIn, RowsResult, Script
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/intake/feeds", tags=["lead-feeds"])


@router.get("", response_model=FeedList)
async def list_feeds(session: DbSession, _actor: MarketingAdmin) -> FeedList:
    """Every lead feed with its health (last row, counts, rejected rows), the integration keys to pick from, and the lead fields a column can be mapped to."""
    return await feeds.listing(session)


@router.post("", response_model=Feed, status_code=201)
async def create_feed(body: FeedBody, session: DbSession, actor: MarketingAdmin) -> Feed:
    """Add a feed. Its leads wait in the lead inbox, Marketing side, filed under the feed's channel and form."""
    return await feeds.create(session, actor.user_id, body)


@router.put("/{feed_id}", response_model=Feed)
async def change_feed(feed_id: uuid.UUID, body: FeedChange, session: DbSession, _actor: MarketingAdmin) -> Feed:
    """Edit a feed. The switch (enabled) turns the feed's integration key off, or back on if the feed turned it off."""
    return await feeds.change(session, feed_id, body)


@router.delete("/{feed_id}", status_code=204)
async def delete_feed(feed_id: uuid.UUID, session: DbSession, _actor: MarketingAdmin) -> Response:
    """Delete a feed and its row log. Leads it already sent stay in the inbox."""
    await feeds.remove(session, feed_id)
    return Response(status_code=204)


@router.get("/{feed_id}/script", response_model=Script)
async def feed_script_text(feed_id: uuid.UUID, session: DbSession, _actor: MarketingAdmin, origin: Annotated[str, Query(max_length=200, description="The CRM's address, e.g. https://gtm.beacon.li.")]) -> Script:
    """The Apps Script for this feed with its URL filled in. The key is never in it."""
    feed = await feeds.load(session, feed_id)
    base = origin.strip().rstrip("/")
    if not re.match(r"^https?://[A-Za-z0-9.\-:]+$", base):
        raise Forbidden("Send the CRM's address as origin, like https://gtm.beacon.li.")
    return Script(filename=f"lead-feed-{re.sub(r'[^a-z0-9]+', '-', feed.name.lower()).strip('-') or 'feed'}.gs", text=feed_script.render(feed.name, f"{base}/api/v2/intake/feeds/{feed.id}/rows"))


@router.post("/{feed_id}/rows", response_model=RowsResult, status_code=202)
async def receive_feed_rows(feed_id: uuid.UUID, body: RowsIn, session: DbSession, key: keys.Sender) -> RowsResult:
    """For the feed's sender, with the feed's integration key in X-Beacon-Key: up to 100 rows as {column: value}; the feed's column map turns them into leads.

    Leads wait in the lead inbox; nothing is sent. A bad row is reported with its reason and never stops the rest.
    """
    feed = await feeds.load(session, feed_id)
    if feed.key_id != key.id:
        raise Forbidden("That integration key isn't this feed's key.")
    if not feed.enabled:
        raise Forbidden("This lead feed is switched off.")
    return await feeds.receive_rows(session, feed, key, body.rows)
