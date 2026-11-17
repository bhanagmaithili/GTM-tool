"""The Studio slot ``marketing.advocacy.review_ask`` (D40-1): Studio writes the wording of one Review ask. Behind its own switch (``review_ask_agent_on``, off) and an off slot.

Studio gets the piece id, the site and the standard wording with its placeholders. Never a customer name, a domain, a contact or the review link's account id. Its answer only replaces the wording of a
DRAFT piece, and only if it keeps the {name} and {link} placeholders; it never changes the piece's status, so the account owner still approves and sends. A failure leaves the standard wording.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.sourcing.models import StudioRunRecord

SLOT = "marketing.advocacy.review_ask"
RUN_TYPE = "review_ask"
MAX_BODY = 3000
STANDARD = (
    "Hi {name},\n\nThank you for working with us. If Beacon has been useful, would you share a short review? It takes about five minutes and helps other teams find us:\n\n{link}\n\n"
    "No pressure at all, and thank you either way."
)  # the same words as review_ask.BODY, kept here so this module doesn't import it (it is imported by the Studio runner)


def _piece_of(run: StudioRunRecord) -> uuid.UUID | None:
    value = (run.request or {}).get("piece_id")
    return uuid.UUID(str(value)) if value else None


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What Studio gets: the piece id, the site and the standard wording. No names, no domains, no contacts, no account id."""
    found = _piece_of(run)
    piece = await session.get(Piece, found) if found else None
    if piece is None or piece.kind != "review_ask" or piece.status != "draft":
        raise StudioError("That review ask has gone, or is past the draft stage, since this was queued.")
    return {
        "run_type": RUN_TYPE, "crm_piece_id": str(piece.id), "site": (run.request or {}).get("site"), "standard_wording": STANDARD,
        "rules": "Keep {name} and {link} exactly as written. One short, warm, one-to-one email. No pressure, no incentives.", "nothing_is_sent": True,
    }  # fmt: skip


def wording_in(output: Any) -> str | None:
    """The new wording in what Studio answered, if it is usable: text, within the length cap, and still carrying both placeholders."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            output = {"body": output}
    text = (output.get("body") or output.get("wording") or output.get("text")) if isinstance(output, dict) else None
    text = str(text).strip() if text else ""
    return text if text and len(text) <= MAX_BODY and "{name}" in text and "{link}" in text else None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the answer once. Only a draft's wording changes; any other answer leaves the standard wording. Never a status change, never a send."""
    run.status, run.ended_at, run.error = status, now, error
    if run.ingested_at is not None:
        return
    run.ingested_at = now
    found = _piece_of(run)
    piece = await session.get(Piece, found) if found else None
    if piece is None or piece.status != "draft":
        return
    text = wording_in(output) if status == "succeeded" and not partial else None
    if text:
        piece.body, piece.updated_at = text, now
    session.add(PieceEvent(piece_id=piece.id, kind="edited", by_id=None, body="Wording written by Studio" if text else f"Studio couldn't write it ({error or 'no usable wording'}); the standard wording stands", created_at=now))


async def note_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """A run that never started: the piece keeps the standard wording, and its history says so."""
    found = _piece_of(run)
    piece = await session.get(Piece, found) if found else None
    if piece is not None:
        session.add(PieceEvent(piece_id=piece.id, kind="edited", by_id=None, body=f"Studio couldn't write it ({run.error or 'the run did not start'}); the standard wording stands", created_at=now))
