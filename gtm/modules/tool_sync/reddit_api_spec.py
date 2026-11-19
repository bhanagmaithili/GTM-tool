"""Reddit (community reading): the app login the community scout uses to read subreddits through Reddit's official API. Read only, OFF until Rakesh registers a Reddit app and switches it on.

It writes no numbers. The daily run only proves the login still works (a failure shows on the card with one admin task). ``client_for`` is what the scout calls: a client when the connection is saved and on, else None.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.integrations.reddit_api import RedditApi
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

TOOL = "reddit_api"


def _client(values: dict[str, str]) -> RedditApi:
    return RedditApi(values["client_id"], values["client_secret"], user_agent=values.get("user_agent"), test_sub=values.get("test_subreddit"))


async def _test(client: RedditApi) -> str:
    await client.check()
    return "working: signed in to Reddit and read one post."


async def _fetch(client: RedditApi, day: date) -> list[Site]:
    await client.check()
    return []


async def client_for(session: AsyncSession) -> RedditApi | None:
    """A Reddit reader when the connection is saved and switched on; None otherwise (the scout then says 'Reddit is not connected')."""
    from gtm.modules.tool_sync import service

    row = await service.peek(session, TOOL)
    if not row.enabled or not service._ready(SPEC, row):  # noqa: SLF001
        return None
    return _client(service._values(SPEC, row))  # noqa: SLF001


SPEC = ToolSpec(
    tool=TOOL,
    label="Reddit (community reading)",
    about="Lets the community scout read the newest posts of the subreddits on the watch list through Reddit's official API (read only; nothing is posted). Register a Reddit app (type: script) and paste its client id and secret.",
    fields=(
        Field("client_id", "Reddit app client id"),
        Field("client_secret", "Reddit app client secret", secret=True),
        Field("user_agent", "User-agent string (Reddit asks for one that names the app, e.g. web:beacon-crm:1.0 (by /u/yourname))", optional=True),
        Field("test_subreddit", "Community for Test connection (optional, e.g. ERP)", optional=True),
    ),
    cadence="daily",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    catch_up=False,
    csv_fallback="Without it the scout cannot read Reddit; add the threads by hand on Marketing > Community.",
)
__all__ = ["SPEC", "ToolError", "client_for"]
