"""Publish to a tool, YouTube video (option B): a person uploads the finished video on our channel and pastes its link; the CRM only watches that video.

On final approval (the file stage) the card says to upload on the channel and paste the link. The hourly check reads the video through the channel's saved YouTube connection (read only):
private or unlisted is "Uploaded, not public yet", public and processed turns the piece Live with the watch address. It never uploads, changes a privacy setting or publishes: the client has
only reads. A link to another channel's video is refused. No key is shown or logged.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.integrations.youtube import YouTube
from gtm.modules.content import tool_publish as rules
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row

SLOT = "marketing.youtube_publish"
TOOL = "youtube"
NEEDED = ("client_id", "client_secret", "refresh_token", "channel_id")
ASK = "Upload the video on our YouTube channel, then paste its link here. The CRM uploads nothing."
WAITING = "Waiting for the YouTube link."
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def video_id(link: str | None) -> str | None:
    """The 11-character video id from a watch, short, shorts, live or embed link; None when the text is not a YouTube video link."""
    parts = urlparse((link or "").strip())
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    found: str | None = None
    if host == "youtu.be":
        found = parts.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com"):
        if parts.path == "/watch":
            found = (parse_qs(parts.query).get("v") or [""])[0]
        else:
            head = parts.path.strip("/").split("/")
            found = head[1] if len(head) > 1 and head[0] in ("shorts", "live", "embed", "v") else None
    return found if found and _ID.match(found) else None


async def _connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> YouTube:
    values = await values_for(session, TOOL, NEEDED)
    return YouTube(values["client_id"], values["client_secret"], values["refresh_token"], values["channel_id"])


async def _why_not(session: AsyncSession, settings: dict[str, Any]) -> str | None:
    try:
        await values_for(session, TOOL, NEEDED)
    except NotConnected as error:
        return rules.words_of(error)
    return None


async def _start(call: Call, piece: Piece, row: Row) -> Outcome:
    """On final approval: nothing is sent anywhere. The card asks for the upload and the link."""
    return Outcome(state="staged", note=ASK)


async def _check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read only: is the pasted video on our channel, and is it public yet."""
    link = str((row.details or {}).get("youtube_link") or "").strip()
    if not link:
        return Outcome(note=WAITING) if row.note != WAITING else None
    found = video_id(link)
    if found is None:
        return Outcome(note="That isn't a YouTube video link. Paste the video's own address.")
    try:
        video = await call.client.video(found)
    except ToolError as error:
        raise ToolSaysNo(str(error)) from None
    if video is None:
        return Outcome(note="YouTube has no video with that link, or it is private to someone else. Check the link.")
    channel = str((await values_for(call.session, TOOL, ("channel_id",)))["channel_id"]).strip()
    if video.get("channel_id") and video["channel_id"] != channel:
        return Outcome(note="That video is on another channel, not ours. Paste the link of the one on our channel.")
    privacy, upload = str(video.get("privacy") or ""), str(video.get("upload") or "")
    if privacy == "public" and upload == "processed":
        return Outcome(state="live", url=f"https://www.youtube.com/watch?v={found}", note=None, details={"video_id": found, "youtube_privacy": privacy})
    words = {"private": "Uploaded, still private.", "unlisted": "Uploaded, unlisted: not public yet."}.get(privacy, "Uploaded, not public yet.")
    return Outcome(note=words, details={"video_id": found, "youtube_privacy": privacy or None, "youtube_upload": upload or None})


async def _connected(session: AsyncSession) -> bool:
    """Is the tool's connection saved and on? While it is not, the piece is posted by hand as with the slot off (no failed row, no red panel)."""
    try:
        await values_for(session, TOOL, NEEDED)
    except NotConnected:
        return False
    return True


ADAPTER = Adapter(
    connected=_connected, slot=SLOT, label="YouTube video", kinds=("video",), first_state="staged", connect=_connect, check=_check, start=_start, why_not=_why_not,
    actions=(), setting_names=("channel_url",), detail_names=("youtube_link",), edit_when=("none", "failed", "staged"), no_hand_posting=True,
    words={"staged": "Upload on YouTube", "live": "Public on YouTube", "failed": "Not on YouTube"},
)  # fmt: skip
