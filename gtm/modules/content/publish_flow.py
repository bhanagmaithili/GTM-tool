"""The publish step, the seams P2 will plug into (nothing here calls Studio or the website, and nothing is scheduled yet).

- `start(...)` (P2): the Studio Publisher is asked to put the approved text on the website STAGING area; the answer comes back on the shared Studio results callback.
- `apply_result(...)`: what a Studio answer does to a piece. Idempotent: a repeat of the same answer changes nothing, and an answer carrying an old key is ignored.
- `check_status(...)` (P2): asks the Publisher whether the staged page is live. Called by a scheduled check (no scheduler yet) and by the Refresh status button.
- A page is live only when the check says so; then the existing Mark as posted code runs (so the asset, the posted URL and the S3 Measure task follow). There is no Promote and no key in the CRM.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import posting, publish, service
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

NOT_CONNECTED = "The website check isn't connected yet."


async def apply_result(session: AsyncSession, piece: Piece, result: dict) -> bool:
    """Apply one Studio answer {idempotency_key, state: staged|live|failed, staging_url, live_url, note}. Returns True when the piece changed.
    Stale (a key that is not the current attempt's) and repeated answers are ignored; a live answer runs Mark as posted. Does not commit."""
    if not piece.publish_key or result.get("idempotency_key") != piece.publish_key:
        return False
    state = result.get("state")
    piece.publish_checked_at = utc_now_naive()
    if state == piece.publish_state:
        return False
    if state == "staged":
        publish.move(piece, "staged")
        piece.staging_url, piece.publish_note = result.get("staging_url") or piece.staging_url, None
    elif state == "live":
        publish.move(piece, "live")
        piece.live_url = (result.get("live_url") or "").strip() or None
        piece.publish_note = None
        if piece.live_url and piece.status == "approved":
            await posting.apply_posted(session, None, piece, piece.live_url)  # the existing Mark as posted: asset, posted URL, so S3 Measure follows
    elif state == "failed":
        publish.move(piece, "failed")
        piece.publish_note = service.tidy(result.get("note")) or "The website step failed."
    else:
        raise Conflict("That answer from the website step isn't one this page knows.")
    return True


async def check_status(session: AsyncSession, piece: Piece) -> None:
    """P2: ask the Studio Publisher whether the staged page is live (payload stage 'status'). Not connected yet."""
    raise Conflict(NOT_CONNECTED)
