"""The publish step, the flow: sending a piece to the website staging area, what a Studio answer does to a piece, and the status check.

The contract with the Studio Publisher (slot marketing.content_publish, a webhook, OFF until an admin turns it on and pastes it; the Framer key lives in Studio only):
- the CRM asks with `publish.payload(piece, stage)`; stage 'publish' = put the approved text on the website staging area (in the section's CMS collection), stage 'status' = is it live yet.
- Studio answers on the shared POST /api/v1/studio/results with {piece_id, idempotency_key, stage, status: staged|live|edited|removed|failed, staging_url, live_url, framer_item_id, error}.
`apply_result` applies one answer: idempotent (a repeat changes nothing), an answer carrying an old key is ignored, and a live answer runs Mark as posted. There is no Promote and no manual Mark as posted for such a piece.

The calls to Studio themselves are phase P2 and are injected (`start`, `ask`); until they exist nothing leaves 'none' and the check says it isn't connected. Nothing here sends, posts or switches anything.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import live_asset, posting, publish, publish_audit, publish_follow, service
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
NOT_CONNECTED = "The website check isn't connected yet."
RESULT_KEYS = ("piece_id", "idempotency_key", "stage", "status", "staging_url", "live_url", "framer_item_id", "error")  # the answer's exact shape (pinned by a test)
STAGES = ("publish", "status")
STATUSES = {"publish": ("staged", "failed"), "status": ("staged", "live", "edited", "removed", "failed")}
CHECK_BATCH = 100

Ask = Callable[[AsyncSession, dict[str, Any]], Awaitable[dict[str, Any] | None]]


class NotConnected(Conflict):
    """The Studio Publisher is not on or not connected yet (the slot is OFF, or P2's call is not built)."""

    def __init__(self) -> None:
        super().__init__(NOT_CONNECTED)


async def ask_studio(session: AsyncSession, payload: dict[str, Any]) -> dict[str, Any] | None:
    """The status call to the Studio Publisher (the slot's webhook): queues one run; the answer arrives later on the shared results route and is applied by `publish_studio.finish`. While the slot is OFF it says so."""
    from gtm.modules.content import publish_studio

    if not await publish.slot_on(session):
        raise NotConnected()
    return await publish_studio.ask(session, payload)


async def begin(session: AsyncSession, piece: Piece, by_id, start: Ask | None = None) -> bool:
    """Send an approved page or article to the website staging area (P2 gives `start`, the Studio call). Returns False when this attempt is already running (a repeat of the same key changes and triggers nothing).
    A new attempt makes a new key, moves the piece to 'publishing' and starts the before-publish audits once; a failure of the start is kept on the piece as 'failed' (retryable), never raised."""
    if start is None:
        raise NotConnected()  # nothing leaves 'none' without the Studio call
    if not publish.eligible(piece) or piece.status != "approved":
        raise Conflict("Only an approved page, article or comparison page goes to the website.")
    if piece.publish_state == "publishing" and piece.publish_key:
        return False
    if need := publish.missing(piece):
        raise Conflict(f"Fill in {', '.join(need)} first.")
    collection = await publish.collection_of(session, piece.publish_target)
    if not collection:
        raise Conflict("An admin has to set the website collection for this section first.")
    publish.move(piece, "publishing")
    piece.publish_key, piece.publish_requested_by_id, piece.publish_note = publish.new_key(), by_id, None
    piece.updated_at = utc_now_naive()
    await session.flush()
    await publish_audit.trigger_before_publish(session)  # once per attempt; never blocks
    try:
        await start(session, publish.payload(piece, "publish", collection))
    except Exception:  # noqa: BLE001 - the piece keeps a plain note and can be sent again
        logger.exception("Starting the website step failed")
        publish.move(piece, "failed")
        piece.publish_note = "The website step could not be started."
    return True


async def apply_result(session: AsyncSession, piece: Piece, result: dict[str, Any]) -> bool:
    """Apply one Studio answer (RESULT_KEYS). Returns True when the piece changed. A key that is not the current attempt's, an answer for another piece, a repeat, and anything after live are ignored.
    A first 'staged' makes the deploy task and raises the page-on-staging event; 'live' runs Mark as posted; 'edited' and 'removed' are flags the check sets (not the end). Does not commit."""
    if not piece.publish_key or result.get("idempotency_key") != piece.publish_key or str(result.get("piece_id") or piece.id) != str(piece.id):
        return False
    stage, status = result.get("stage"), result.get("status")
    if stage not in STAGES or status not in STATUSES[stage]:
        raise Conflict("That answer from the website step isn't one this page knows.")
    if piece.publish_state == "live":
        return False
    now = utc_now_naive()
    piece.publish_checked_at = now
    if status == piece.publish_state:
        return False
    before = piece.publish_state
    live_url = (result.get("live_url") or "").strip()
    if status == "live" and not live_url:
        raise Conflict("A live answer has to carry the live address.")
    publish.move(piece, status)
    if result.get("framer_item_id"):
        piece.framer_item_id = str(result["framer_item_id"])[:120]
    if status == "staged":
        piece.staging_url, piece.publish_note = result.get("staging_url") or piece.staging_url, None
        if before == "publishing":
            await publish_follow.on_staged(session, piece, now)
    elif status == "live":
        piece.live_url, piece.publish_note = live_url, None
        await publish_follow.close_task(session, piece, now)  # the Deploy in Framer task closes itself
        if piece.status == "approved":
            await live_asset.before_posted(session, piece, live_url)  # A3-3: an asset that already has this address is the page's asset, not a second one
            await posting.apply_posted(session, None, piece, live_url)  # the existing Mark as posted: asset, posted URL, so S3 Measure follows
            await live_asset.after_posted(session, piece)  # A3-3: the tracked link, once
        await publish_audit.trigger(session, "after_deploy")  # X-10: the deploy is seen live, then the page is posted; each starts the audits set to run then (import-tolerant, never blocks)
        await publish_audit.trigger(session, "after_posted", {"asset_id": str(piece.asset_id)} if piece.asset_id else None)  # live_page checks this page
    elif status == "failed":
        piece.publish_note = service.tidy(result.get("error")) or "The website step failed."
    else:  # edited, removed
        piece.publish_note = "The staged copy was changed on the website." if status == "edited" else "The staged copy is no longer on the website."
    piece.updated_at = now
    return True


async def check_status(session: AsyncSession, piece: Piece, ask: Ask | None = None) -> bool:
    """Ask the Publisher whether the staged page is live, edited or removed, and apply the answer. Returns True when the piece changed. Without a connected call it says so (the Refresh status button shows that)."""
    if piece.publish_state not in publish.CHECKED_STATES or piece.status != "approved":
        return False
    if ask is None:
        if not await publish.slot_on(session):
            raise NotConnected()
        ask = ask_studio
    answer = await ask(session, publish.payload(piece, "status"))
    piece.publish_checked_at = utc_now_naive()
    if not answer:
        return False
    return await apply_result(session, piece, {"piece_id": str(piece.id), "idempotency_key": piece.publish_key, "stage": "status", **answer})


async def check_all(session: AsyncSession, ask: Ask | None = None, *, strict: bool = False) -> dict[str, int]:
    """The hourly check, and the list's Refresh status: every piece that is staged or edited, oldest check first. While the slot is OFF it does nothing (strict: the button says it isn't connected).
    One piece failing never stops the others. The caller commits."""
    if ask is None and not await publish.slot_on(session):
        if strict:
            raise NotConnected()
        return {"checked": 0, "changed": 0}
    rows = (await session.scalars(select(Piece).where(Piece.publish_state.in_(publish.CHECKED_STATES), Piece.status == "approved").order_by(Piece.publish_checked_at.asc().nulls_first(), Piece.id).limit(CHECK_BATCH))).all()
    checked = changed = 0
    for piece in rows:
        try:
            changed += int(await check_status(session, piece, ask))
            checked += 1
        except NotConnected:
            if strict:
                raise
            break
        except Conflict as error:
            logger.warning("Status check of piece %s was refused: %s", piece.id, error)
        except Exception:  # noqa: BLE001 - one piece never stops the others
            logger.exception("Status check of piece %s failed", piece.id)
    return {"checked": checked, "changed": changed}
