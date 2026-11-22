"""Where the approved page goes and what its call-to-action points at, for the package call (top level of the call, next to utm_rules and payload_spec).

- cta: the demo_request route and its one destination (the website's request-a-demo page).
- expected_page_url: the page's address on the website = the channel's current Live address pattern with the piece's slug ({slug}), else the Framer slot's live_page_base + slug, else the piece's Post address. Left out when none is set: nothing is guessed.
Both only describe; nothing is called, posted or sent. The CRM stores no llms.txt section, so none is sent.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import draft_text
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_models import PublishSlotRecord as Slot
from gtm.modules.content.tool_publish_registry import for_piece

DEMO_REQUEST_URL = "https://www.beacon.li/request-a-demo"  # Rakesh, 19 Nov: the demo_request destination
CTA = {"route": "demo_request", "destination_url": DEMO_REQUEST_URL}
PAGE_KINDS = ("page", "comparison_page", "listing", "article", "case_study")


SLUG_MAX = 60  # Framer's slug limit (v2_framer.LIMITS["slug"])
_TEST_MARK = re.compile(r"^\s*\[test\]\s*", re.IGNORECASE)


def slug_from_title(title: str | None, pattern: str = "") -> str:
    """A slug made from the piece's title when it has none: lowercase ASCII letters, digits and single hyphens, at most 60 characters. A leading [TEST] marker word is dropped; it stays as 'test-' only when the address pattern does not already hold 'test-'."""
    text = title or ""
    marked = bool(_TEST_MARK.match(text))
    text = _TEST_MARK.sub("", text)
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    core = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    if not core:
        return ""
    if marked and "test-" not in pattern.lower():
        core = f"test-{core}"
    return core[:SLUG_MAX].strip("-")


def _slug_of(piece: Piece, pattern: str = "") -> str:
    """The piece's own slug (publish_slug, or the draft's), else one made from its title. Never the Marketing team's test item."""
    from gtm.integrations.framer import TEST_SLUG  # lazy

    slug = draft_text.view(piece.body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug, None, piece.kind).slug.strip("/") or slug_from_title(piece.title, pattern)
    return "" if slug == TEST_SLUG else slug


async def page_slug(session: AsyncSession, piece: Piece) -> str:
    """The slug the package is made with (the same one in expected_page_url, the piece sent to Studio and so the tracked links)."""
    return _slug_of(piece, await _live_pattern(session, piece))


def _web(value: object) -> str:
    text = str(value or "").strip()
    return text if text.lower().startswith(("http://", "https://")) else ""


async def _live_pattern(session: AsyncSession, piece: Piece) -> str:
    """The channel's CURRENT "Live address pattern" (channel setup, read now: a slot made before it was saved never held it)."""
    from gtm.modules.content import piece_fields  # lazy: the content package imports content_sequences

    record = piece_fields.record_of(await piece_fields.records(session), piece.channel)
    section = (((record.setup or {}).get("sections") or {}).get("Destination and publishing") or {}) if record is not None else {}
    return _web(section.get("live_pattern"))


async def expected_page_url(session: AsyncSession, piece: Piece) -> str | None:
    """Worked out when the package is made: the channel's current Live address pattern ({slug} is the piece's slug), else the Framer slot's live_page_base + slug, else the piece's own Post address."""
    pattern = await _live_pattern(session, piece)
    slug = _slug_of(piece, pattern)
    if pattern and slug:
        return pattern.replace("{slug}", slug) if "{slug}" in pattern else f"{pattern.rstrip('/')}/{slug}"
    adapter = for_piece(piece)
    slot = await session.get(Slot, adapter.slot) if adapter else None
    base = str((slot.settings or {}).get("live_page_base") or "").strip().rstrip("/") if slot is not None else ""
    if _web(base) and slug:
        return f"{base}/{slug}"
    return _web(piece.posted_url) or None


async def extras(session: AsyncSession, piece: Piece) -> dict[str, Any]:
    """The top-level keys to add to a package call for this piece (a website page or article); empty for other kinds."""
    if piece.kind not in PAGE_KINDS:
        return {}
    out: dict[str, Any] = {"cta": dict(CTA)}
    if url := await expected_page_url(session, piece):
        out["expected_page_url"] = url
    return out
