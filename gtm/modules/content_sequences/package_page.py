"""Where the approved page goes and what its call-to-action points at, for the package call (top level of the call, next to utm_rules and payload_spec).

- cta: the demo_request route and its one destination (the website's request-a-demo page).
- expected_page_url: the page's address on the website = the Framer publish slot's live_page_base + the piece's own slug (the slug the Framer write would use). Left out when the slot has no base or the
  piece has no slug yet: nothing is guessed.
Both only describe; nothing is called, posted or sent. The CRM stores no llms.txt section, so none is sent.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import draft_text
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_models import PublishSlotRecord as Slot
from gtm.modules.content.tool_publish_registry import for_piece

DEMO_REQUEST_URL = "https://www.beacon.li/request-a-demo"  # Rakesh, 19 Nov: the demo_request destination
CTA = {"route": "demo_request", "destination_url": DEMO_REQUEST_URL}
PAGE_KINDS = ("page", "comparison_page", "listing", "article", "case_study")


async def expected_page_url(session: AsyncSession, piece: Piece) -> str | None:
    adapter = for_piece(piece)
    slot = await session.get(Slot, adapter.slot) if adapter else None
    base = str((slot.settings or {}).get("live_page_base") or "").strip().rstrip("/") if slot is not None else ""
    slug = draft_text.view(piece.body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug, None, piece.kind).slug.strip("/")
    return f"{base}/{slug}" if base.lower().startswith(("http://", "https://")) and slug else None


async def extras(session: AsyncSession, piece: Piece) -> dict[str, Any]:
    """The top-level keys to add to a package call for this piece (a website page or article); empty for other kinds."""
    if piece.kind not in PAGE_KINDS:
        return {}
    out: dict[str, Any] = {"cta": dict(CTA)}
    if url := await expected_page_url(session, piece):
        out["expected_page_url"] = url
    return out
