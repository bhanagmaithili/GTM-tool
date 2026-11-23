"""Publish to a tool: a LinkedIn post (asks B12-2 and B13-3). A company post goes up on the company page; a founder's post goes up as the founder, from their own connection.

On approval the piece becomes Ready to post and nothing is sent to LinkedIn. The post goes up only when its author (or an admin, for the company page) clicks Post, once: a piece that
already has a LinkedIn post is never posted again. For a week after, the hourly check asks whether the post is still there and says so on the piece if it is gone; it never re-posts.

A founder's own LinkedIn connection is not built yet (ask B13-2), so today a founder post gets a plain note to post it by hand, and Mark as posted keeps working.
This module holds no key: the page's keys come from its saved connection in Settings, Integrations, and are only handed to the LinkedIn client.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import linkedin_version
from gtm.integrations.linkedin_posts import MAX_TEXT, LinkedInPosts, post_url
from gtm.modules.content import image_push
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import Action, Adapter, Call, NotConnected, Outcome, ToolSaysNo, words_of
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.platform.errors import Forbidden

SLOT = "marketing.social_publish"
PAGE_TOOL = "linkedin_page"  # the saved connection in Settings, Integrations
PAGE_FIELDS = ("client_id", "client_secret", "refresh_token")
WATCH_DAYS = 7
NO_PAGE_ID = "An admin has to set the LinkedIn page id on the slot first."
BY_HAND = "Its author hasn't connected their own LinkedIn yet, so the CRM can't post it for them. Post it on LinkedIn by hand and mark it as posted."
GONE = "This post is no longer on LinkedIn."
AUTHOR_ONLY = "Only its author can post this: it goes up on their own LinkedIn."
EMPTY = "There is no text to post. Nothing was sent to LinkedIn."
TOO_LONG = "A LinkedIn post can be {limit} characters at most and this one is {size}. Nothing was sent to LinkedIn."


@dataclass(frozen=True)
class Connection:
    """What a step is handed: the LinkedIn client, who the post goes up as, and whether that is a person's own LinkedIn (then only they may post)."""

    client: Any
    author_urn: str
    own: bool = False


def client_for(values: dict[str, str], version: str | None = None) -> Any:
    """The LinkedIn client for one saved connection. Tests put a fake here."""
    return LinkedInPosts(values["client_id"], values["client_secret"], values["refresh_token"], version=version)


async def author_connection(session: AsyncSession, user_id: uuid.UUID | None) -> dict[str, str] | None:
    """A person's own saved LinkedIn connection: client_id, client_secret, refresh_token and person_id (their LinkedIn member id). None while they have not connected.

    Nobody has built the per-person connection yet (ask B13-2), so this is None for everyone today. B13-2 fills this one function; the rest of the founder path is already here.
    """
    return None


def _page_id(settings: dict[str, Any]) -> str:
    """The page id an admin saved on the slot; a pasted `urn:li:organization:123` is taken as 123."""
    return str(settings.get("organization_id") or "").strip().rsplit(":", 1)[-1].strip()


def _version(settings: dict[str, Any]) -> str | None:
    given = str(settings.get("api_version") or "").strip()
    return given if linkedin_version.valid(given) else None


async def connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> Connection:
    if piece.kind == "founder_post":
        own = await author_connection(session, piece.author_id)
        if not own or not own.get("person_id"):
            raise NotConnected(BY_HAND)
        return Connection(client_for(own, _version(settings)), f"urn:li:person:{own['person_id']}", own=True)
    values = await values_for(session, PAGE_TOOL, PAGE_FIELDS)
    if not (page := _page_id(settings)):
        raise NotConnected(NO_PAGE_ID)
    return Connection(client_for(values, _version(settings) or _version({"api_version": values.get("api_version")})), f"urn:li:organization:{page}")


async def start(call: Call, piece: Piece, row: Row) -> Outcome:
    """On approval: ready for its author's click. Nothing is sent to LinkedIn."""
    return Outcome(state="ready")


async def post(call: Call, piece: Piece, row: Row) -> Outcome:
    """The Post click: one post, once."""
    link: Connection = call.client
    if link.own and (call.actor is None or call.actor.user_id != piece.author_id):
        raise Forbidden(AUTHOR_ONLY)
    if row.external_id:  # it is already on LinkedIn: never a second post
        return Outcome(state="live", url=post_url(row.external_id))
    text = (await image_push.words_for(call.session, piece.id, piece.body or "")).strip()  # a picture reference reads [image: name], never raw
    if not text:
        raise ToolSaysNo(EMPTY)
    if len(text) > MAX_TEXT:
        raise ToolSaysNo(TOO_LONG.format(limit=MAX_TEXT, size=len(text)))
    urn = await link.client.create_post(link.author_urn, text)
    return Outcome(state="live", external_id=urn, url=post_url(urn), details={"watch_until": (call.now + timedelta(days=WATCH_DAYS)).isoformat()})


async def check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read-only: is a live post still on LinkedIn. Never re-posts."""
    if row.state != "live" or not row.external_id:
        return None
    link: Connection = call.client
    if await link.client.post_exists(row.external_id):
        return None
    return Outcome(note=GONE, details={"removed": True, "watch_until": None})


async def why_not(session: AsyncSession, settings: dict[str, Any]) -> str | None:
    """For the slot's card: what is missing before a company post can go up (None = ready)."""
    try:
        await values_for(session, PAGE_TOOL, PAGE_FIELDS)
    except NotConnected as error:
        return words_of(error)
    return None if _page_id(settings) else NO_PAGE_ID


async def _connected(session: AsyncSession) -> bool:
    """Is the tool's connection saved and on? While it is not, the piece is posted by hand as with the slot off (no failed row, no red panel)."""
    try:
        await values_for(session, PAGE_TOOL, PAGE_FIELDS)
    except NotConnected:
        return False
    return True


ADAPTER = Adapter(
    slot=SLOT,
    connected=_connected, label="LinkedIn post",
    kinds=("post", "founder_post"),
    first_state="ready",
    connect=connect,
    check=check,
    start=start,
    actions=(Action("post", "Post", ("ready",), post, who="author", confirm="This posts it on LinkedIn now, for everyone to see."),),
    why_not=why_not,
    setting_names=("organization_id", "api_version"),
    words={"ready": "Ready to post", "live": "Posted", "failed": "Not posted"},
)
