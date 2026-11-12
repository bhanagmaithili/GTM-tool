"""The honest Watchtower tag on a LinkedIn step (Rakesh, 12 Nov): confirmed by Watchtower, waiting for it, done on the rep's word, or marked sent by the rep.

Read from the step's own columns, and for a step that is sent without a confirmation, from the touch it logged (activities, one query for the whole list)."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.linkedin_touch import _activities
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.platform.types import UtcDatetime

CONFIRMED, WAITING, REP_WORD, REP_MARKED = "confirmed", "waiting", "rep_word", "rep_marked"
_OVER = ("skipped", "discarded")
SETTLE_PREFIX = "Marked done on the rep's word"
SETTLED_WHY = "Settled on the rep's word (12 Nov)"
EXPIRED_WHY = "Not checked by Watchtower within 48 hours"
WORD_WHY = "Done on the rep's word; Watchtower did not confirm it"
ALREADY_CODE = "already_connected"  # the delivery reason code a connect step carries when the person was already connected: nothing was sent from the CRM
ALREADY_WHY = "Already connected on LinkedIn: no invitation was sent from the CRM"
_EXPIRED_MARK = "not checked by Watchtower within 48 hours"


class WatchtowerTag(BaseModel):
    state: Literal["confirmed", "waiting", "rep_word", "rep_marked"]
    at: UtcDatetime | None = Field(None, description="confirmed: when Watchtower saw it.")
    why: str | None = Field(None, description="rep_word: how it came to be settled on their word, for a tooltip.")


def _touch_tag(draft: Any, touch: Any) -> WatchtowerTag:
    """A step that is sent with no Watchtower confirmation on it: read what its touch says."""
    if touch is None:
        return WatchtowerTag(state=REP_MARKED)
    if touch.via == "watchtower":
        return WatchtowerTag(state=CONFIRMED, at=draft.sent_at or touch.created_at)
    if touch.marked == "unchecked":
        content = touch.content or ""
        why = SETTLED_WHY if content.startswith(SETTLE_PREFIX) else EXPIRED_WHY if _EXPIRED_MARK in content else WORD_WHY
        return WatchtowerTag(state=REP_WORD, why=why)
    return WatchtowerTag(state=REP_MARKED)


async def for_drafts(session: AsyncSession, drafts: Iterable[Any]) -> dict[uuid.UUID, WatchtowerTag]:
    """The tag for each LinkedIn step that has one. At most one query, and none unless a step is sent with no confirmation."""
    tags: dict[uuid.UUID, WatchtowerTag] = {}
    need: list[Any] = []
    for draft in drafts:
        if draft.channel not in LINKEDIN_CHANNELS:
            continue
        if draft.linkedin_confirmed_at:
            tags[draft.id] = WatchtowerTag(state=CONFIRMED, at=draft.linkedin_confirmed_at, why=ALREADY_WHY if draft.reason_code == ALREADY_CODE else None)
        elif draft.status == "sent":
            need.append(draft)
        elif draft.status not in _OVER and (draft.linkedin_clicked_at or draft.status == "checking"):
            tags[draft.id] = WatchtowerTag(state=WAITING)
    if need:
        meta = _activities.c["metadata"]
        rows = (await session.execute(
            select(meta["draft_id"].astext.label("draft_id"), meta["via"].astext.label("via"), meta["marked"].astext.label("marked"), func.left(_activities.c.content, 200).label("content"), _activities.c.created_at.label("created_at"))
            .where(_activities.c.type == "linkedin", meta["draft_id"].astext.in_([str(draft.id) for draft in need])).order_by(_activities.c.created_at)
        )).all()  # fmt: skip
        touches = {row.draft_id: row for row in rows}  # the latest touch of each step wins
        for draft in need:
            tags[draft.id] = _touch_tag(draft, touches.get(str(draft.id)))
    return tags
