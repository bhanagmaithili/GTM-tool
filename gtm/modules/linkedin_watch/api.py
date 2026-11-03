"""Settings → LinkedIn watch list (admins), and My day's Engage on LinkedIn. Watchtower's own routes are under /api/v1 (linkedin_send)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Response

from gtm.modules.linkedin_watch import engage, testmode, watchlist
from gtm.modules.linkedin_watch.schemas import EngageList, TestArchived, TestDigestSent, WatchClassifyChange, WatchList, WatchProfileChange, WatchProfileIn, WatchReaderChange, WatchResults, WatchResultsTaken
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["linkedin-watch"])
_NO_CONTENT: dict[str, Any] = {"status_code": 204, "response_class": Response}


def _admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("The LinkedIn watch list is for admins.")


@router.get("/linkedin-watch", response_model=WatchList)
async def get_linkedin_watch_list(session: DbSession, actor: CurrentActor) -> WatchList:
    _admin(actor)
    return await watchlist.view(session, utc_now_naive())


@router.post("/linkedin-watch/profiles", response_model=WatchList)
async def add_linkedin_watch_profile(body: WatchProfileIn, session: DbSession, actor: CurrentActor) -> WatchList:
    _admin(actor)
    await watchlist.add(session, actor.user_id, body, utc_now_naive())
    return await watchlist.view(session, utc_now_naive())


@router.patch("/linkedin-watch/profiles/{profile_id}", response_model=WatchList)
async def edit_linkedin_watch_profile(profile_id: uuid.UUID, body: WatchProfileChange, session: DbSession, actor: CurrentActor) -> WatchList:
    """Edit, pause or resume. Resuming makes its next read a baseline."""
    _admin(actor)
    await watchlist.edit(session, actor.user_id, profile_id, body, utc_now_naive())
    return await watchlist.view(session, utc_now_naive())


@router.post("/linkedin-watch/profiles/{profile_id}/archive", response_model=WatchList)
async def archive_linkedin_watch_profile(profile_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> WatchList:
    """Off the list. Never deleted, and the posts it found stay."""
    _admin(actor)
    await watchlist.archive(session, actor.user_id, profile_id, utc_now_naive())
    return await watchlist.view(session, utc_now_naive())


@router.put("/linkedin-watch/reader", response_model=WatchList)
async def set_linkedin_watch_reader(body: WatchReaderChange, session: DbSession, actor: CurrentActor) -> WatchList:
    """Whose Watchtower reads the list. Everyone else's gets nothing."""
    _admin(actor)
    await watchlist.set_reader(session, actor.user_id, body.user_id, utc_now_naive())
    return await watchlist.view(session, utc_now_naive())


@router.put("/linkedin-watch/classify", response_model=WatchList)
async def set_linkedin_watch_classify(body: WatchClassifyChange, session: DbSession, actor: CurrentActor) -> WatchList:
    """Send new posts to the Intent Tracking Agent to be sorted, or stop. It spends Studio credits, so it starts off."""
    _admin(actor)
    await watchlist.set_classify(session, actor.user_id, body.on, utc_now_naive())
    return await watchlist.view(session, utc_now_naive())


@router.post("/linkedin-watch/test/posts", response_model=WatchResultsTaken)
async def add_linkedin_watch_test_posts(body: WatchResults, session: DbSession, actor: CurrentActor) -> WatchResultsTaken:
    """Test mode: posts as if a watched profile had commented on them. Marked as test everywhere."""
    _admin(actor)
    return await testmode.inject(session, actor.user_id, body, utc_now_naive())


@router.post("/linkedin-watch/test/digest", response_model=TestDigestSent)
async def send_linkedin_watch_test_digest(session: DbSession, actor: CurrentActor) -> TestDigestSent:
    """Test mode: the market intel digest made from test posts only, to Rakesh alone."""
    _admin(actor)
    return TestDigestSent(queued=await testmode.send_digest(session, utc_now_naive()))


@router.post("/linkedin-watch/test/archive", response_model=TestArchived)
async def archive_linkedin_watch_test_data(session: DbSession, actor: CurrentActor) -> TestArchived:
    """Test mode: put every test post away and close every test item. Nothing is deleted."""
    _admin(actor)
    return await testmode.archive(session, actor.user_id, utc_now_naive())


@router.get("/engage/mine", response_model=EngageList)
async def get_my_engage_items(session: DbSession, actor: CurrentActor, show_test: bool = False) -> EngageList:
    found = await engage.mine(session, actor.user_id, utc_now_naive(), show_test=show_test and actor.is_admin)
    return found if actor.is_admin else found.model_copy(update={"test_items": 0})


@router.post("/engage/{item_id}/done", **_NO_CONTENT)
async def mark_engage_item_done(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """The rep engaged by hand. It closes for everyone it was for."""
    await engage.done_by_hand(session, actor.user_id, item_id, utc_now_naive())
