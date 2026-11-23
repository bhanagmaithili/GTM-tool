"""A piece's own fields on the new content flow (Phase 1, track E): is its channel on the new flow, which editor it uses, and which of the channel's required fields are still empty.

Everything here is read-only and only for a piece whose channel has ``mp_channel.new_flow`` on (off for every channel until Rakesh signs the cutover). A piece on any other channel reads exactly as before: new_flow false, nothing missing.
The channel is matched through the registry (``channel_types.entry_of``) like the Publish page does, so a plan channel and a piece's typed channel name meet on the same registry row. The required fields are the channel's own "Content template" setting (never copied here).
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import checkers, draft_text, piece_files, piece_gap, piece_types
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import ContentPiece, MissingField
from gtm.modules.marketing_plan import channel_types
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.errors import Unprocessable

_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
_SOURCE = re.compile(r"\[S:[^\]]+\]")
_COUNT = re.compile(r"\s*\(\d+\)\s*$")  # the count a plan channel carries in its name: "Pillar pages (5)"


async def records(session: AsyncSession) -> dict[str, ChannelRecord]:
    """The channels on the new flow, by their registry name."""
    out: dict[str, ChannelRecord] = {}
    for row in (await session.scalars(select(ChannelRecord).where(ChannelRecord.new_flow.is_(True)))).all():
        if entry := channel_types.entry_of(row.name):
            out.setdefault(entry.name, row)
    return out


def record_of(on: dict[str, ChannelRecord], channel: str | None) -> ChannelRecord | None:
    entry = channel_types.entry_of(channel)
    return on.get(entry.name) if entry else None


async def channel_on(session: AsyncSession, channel: str | None) -> bool:
    """Whether a channel name belongs to a channel whose new flow is on."""
    return record_of(await records(session), channel) is not None


async def own_cta(session: AsyncSession, piece: Piece) -> tuple[str | None, str | None]:
    """The piece's own call to action, for the Framer text: only when its channel is on the new flow. Anywhere else the draft's own call to action is used, exactly as before this slice."""
    return (piece.cta_text, piece.cta_route) if await channel_on(session, piece.channel) else (None, None)


async def byline_for_framer(session: AsyncSession, piece: Piece) -> uuid.UUID | None:
    """Who the Framer Author is: the byline only on a new-flow channel, else the author (as before this slice)."""
    return piece.byline_id if piece.byline_id and await channel_on(session, piece.channel) else None


async def need_new_flow_for(session: AsyncSession, channel: str | None, sent: dict[str, Any]) -> None:
    """Setting the call to action or the editor on a piece whose channel is not on the new flow is refused (422) in plain words. Clearing them (empty or null) is always allowed. The byline is not touched here."""
    if any(sent.get(k) not in (None, "") for k in ("cta_text", "cta_route", "editor")) and not await channel_on(session, channel):
        raise Unprocessable("The call to action and the editor choice are only for pieces on a channel that uses the new content flow. This piece's channel does not yet, so they were not saved.")


def _template(record: ChannelRecord) -> dict[str, Any]:
    return dict(((record.setup or {}).get("sections") or {}).get("Content template") or {})


def rich_editor(piece: Piece, record: ChannelRecord | None) -> bool:
    """The piece's own choice wins, then the channel's Editor setting, then what its Piece type opens (a social post, short answer or video script: plain); rich text when none says."""
    tpl = _template(record) if record else {}
    chosen = piece.editor or tpl.get("editor") or piece_types.default_editor(tpl.get("piece_type"))
    return chosen != "plain"


def _internal_links(body: str) -> int:
    return sum(1 for url in _LINK.findall(body or "") if url.startswith("/") or "beacon.li" in url)


LONG_FORM = ("article", "page", "comparison_page", "listing", "case_study")  # the piece kinds that open the rich editor: the only ones the own-page-links and sources rules apply to


def missing(piece: Piece, record: ChannelRecord, files: int = 0) -> list[tuple[str, str]]:
    """[(field, plain-words reason)] for each ticked required field that is still empty. Cover image is the piece's own cover file; Attachments is its file count (``files``)."""
    tpl = _template(record)
    ticked = set(tpl.get("required_fields") or [])
    body = piece.body or ""
    seen = draft_text.view(body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug, None, piece.kind)
    draft = draft_text.parse(body)
    out: list[tuple[str, str]] = []
    if "Title" in ticked and not (piece.title or "").strip():
        out.append(("title", "Give the piece a title."))
    if "Body" in ticked and not body.strip():
        out.append(("body", "Write or wait for the draft."))
    if "Meta description" in ticked and not seen.meta_description:
        out.append(("meta_description", "Add a meta description (Publish details)."))
    if "Slug" in ticked and not seen.slug:
        out.append(("slug", "Add the page address (slug) (Publish details)."))
    if "Cover image" in ticked and piece.cover_file_id is None:
        out.append(("cover_image", "Attach an image and choose it as the cover (Attachments)."))
    if "Attachments" in ticked and files < 1:
        out.append(("attachments", "Attach at least one file (Attachments)."))
    if "Call to action" in ticked and not (piece.cta_text or (draft and (draft.cta or draft.cta_blocks))):
        out.append(("cta", "Add a call to action (Call to action box)."))
    long_form = piece.kind in LONG_FORM  # own-page links and "a source" are rules of a page or article; a social post, email, script or community answer needs neither (the channel's Required fields ticks still apply)
    if ("Sources" in ticked or (tpl.get("sources_required") is True and long_form)) and not (piece.fact_ids or _SOURCE.search(body) or _LINK.search(body)):
        out.append(("sources", "Add a source: an approved fact, a [S:…] tag or a link to the source."))
    try:
        least = int(tpl.get("internal_links") or 0)
    except (TypeError, ValueError):
        least = 0
    if long_form and least and body.strip() and _internal_links(body) < least:
        out.append(("internal_links", f"Link to at least {least} of our own pages (it has {_internal_links(body)})."))
    return out


async def decorate(session: AsyncSession, pieces: list[Piece], items: list[ContentPiece]) -> None:
    """Fill the new-flow fields on the read: the piece's own cta/editor, whether its channel is on the new flow, the editor to open, and what is still missing."""
    on = await records(session)
    n_files = await piece_files.counts(session, [p.id for p in pieces]) if on else {}
    gaps = await piece_gap.of_pieces(session, pieces)  # the AI answers gap a piece closes: one query for the list
    for piece, item in zip(pieces, items, strict=True):
        item.gap = gaps.get(piece.finding_id) if piece.finding_id else None
        record = record_of(on, piece.channel) if on else None
        if record is not None:  # an old channel reads exactly as before: no call to action or editor choice of its own
            item.cta_text, item.cta_route, item.editor = piece.cta_text, piece.cta_route, piece.editor
        item.new_flow = record is not None
        item.checker_label = checker_label(record) if record else None  # the checker that really runs (the check step's agent); else the channel's Checker choice; none for None, unset or one that does not exist
        item.rich_editor = rich_editor(piece, record)
        item.cover_file_id, item.attachment_count = (piece.cover_file_id, n_files.get(piece.id, 0)) if record else (None, 0)
        item.required_missing = [MissingField(field=f, reason=r) for f, r in missing(piece, record, n_files.get(piece.id, 0))] if record else []


def checker_label(record: ChannelRecord) -> str | None:
    """Which checker the piece page says checked it: the agent the channel template's check step names (the short-format checker on a short channel), else the Content template's Checker choice (a channel with no named agent)."""
    from gtm.modules.marketing_plan import channel_template  # noqa: PLC0415

    template = channel_template.template_of(record.setup)
    step = next((s for s in template.steps if s.enabled and s.agent_action == "checker" and s.studio_agent), None) if template else None
    return (checkers.label_of_agent(step.studio_agent) if step else None) or checkers.label_of(_template(record).get("checker"))


def max_length(record: ChannelRecord) -> int:
    """The channel's own "Maximum length (characters)" (Content template): a whole number above 0, else 0 = no limit (unset, empty, 0, negative or not a number)."""
    try:
        return max(int(_template(record).get("max_length") or 0), 0)
    except (TypeError, ValueError):
        return 0


def too_long(piece: Piece, record: ChannelRecord) -> str | None:
    """A plain sentence when the piece's text is over the channel's own limit (the same text the author reads: a structured draft counts as its written text), else None. This BLOCKS sending for review; the contract's length ranges (S0) stay warnings."""
    limit = max_length(record)
    size = len(draft_text.view(piece.body or "", None, None, None, None, piece.kind).text.strip()) if limit else 0
    return f"Length {size:,} is above the {limit:,} limit for {_COUNT.sub('', record.name).strip()}" if limit and size > limit else None


async def need_required(session: AsyncSession, piece: Piece) -> None:
    """Send for review on a new-flow channel says what is missing, or too long, in words, and stops: never a silent block. Any other channel is unchanged."""
    record = record_of(await records(session), piece.channel)
    if record is None:
        return
    left, over = missing(piece, record, await piece_files.count_of(session, piece.id)), too_long(piece, record)
    if left or over:
        said = ["Fill these in before sending it for review: " + " ".join(reason for _, reason in left)] if left else []
        raise Unprocessable(" ".join([*said, f"{over}. Shorten it before sending it for review."] if over else said))


async def framer_collection(session: AsyncSession, piece: Piece) -> str | None:
    """The Framer collection named in the piece's channel setup (Content template), for a channel on the new flow. Read-through only: the Framer slot's own collection setting still wins, and no channel value means none."""
    record = record_of(await records(session), piece.channel)
    return (str(_template(record).get("framer_collection") or "").strip() or None) if record else None
