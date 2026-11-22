"""Publish by tool, new flow, Framer: the agent's PACKAGED page becomes a DRAFT item in the website's Framer CMS (grid column 7, Blog / Pillar / Comparison). It writes through the existing Framer client (gtm.integrations.framer),
which finds the item by the piece's CRM id (a second press updates the same item) and has no publish or deploy call: the item is always a draft and a person makes it live in Framer. The hourly live check (tool_publish_flow.check_all,
the same row) marks the piece posted when the page is up. Nothing here posts, sends or schedules; a press needs the author or an admin, an approved piece, a package from the agent and the person's yes (``confirmed``)."""
from __future__ import annotations

import html
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.framer import TEST_SLUG
from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_framer import EDITED, NOT_A_DRAFT, _asking, _author, _collection
from gtm.modules.content.tool_publish_framer_channels import BY_SLOT, MAX_FAQ, Channel
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.content.tool_publish_registry import for_piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.platform.errors import Conflict, Forbidden
from gtm.platform.types import utc_now_naive

ASK = "This writes a DRAFT item in Framer. Nothing goes live."
DRAFT_WORDS = "Draft in Framer, not live"
NO_PACKAGE = "There is no package from the agent for this piece yet, so there is nothing to put in Framer."
NOT_CONFIRMED = "Confirm first: " + ASK
NOT_FRAMER = "That piece does not go to Framer."
LIMITS = (("title", "a title"), ("slug", "a page address end (slug)"), ("body_html", "the page text"))


async def package_of(session: AsyncSession, piece_id: uuid.UUID) -> dict[str, Any] | None:
    """The newest run's Framer package for this piece (the agent's {target framer, payload{title, slug, body_html, meta_title, meta_description, faq, author}}), or None."""
    packs = (await session.scalars(select(Run.package).where(Run.piece_id == piece_id, Run.package.is_not(None)).order_by(Run.period_start, Run.created_at))).all()
    found = None
    for pack in packs:  # a later run's package that is not a Framer one replaces an earlier one, as the Publish screen does
        found = pack if isinstance(pack, dict) and pack.get("target") == "framer" and isinstance(pack.get("payload"), dict) else None
    return found


def rows_of(package: dict[str, Any]) -> list[dict[str, str]]:
    """What the Publish screen shows for the package: label and value rows (text only, never the page body)."""
    p = package.get("payload") or {}
    pairs = [("Page title", p.get("title")), ("Slug", p.get("slug")), ("Expected address", package.get("final_url_expected")), ("Author", p.get("author") or "not named"),
             ("FAQ entries", len(p.get("faq") or [])), ("Internal links", len(p.get("internal_links") or []))]
    return [{"label": a, "value": str(b)} for a, b in pairs if b not in (None, "")]


def _faq_html(faq: list[Any]) -> str:
    return "".join(f"<h3>{html.escape(str(i.get('q') or ''))}</h3><p>{html.escape(str(i.get('a') or ''))}</p>" for i in faq if isinstance(i, dict) and i.get("q") and i.get("a"))


def fields_for(channel: Channel, available: list[str], package: dict[str, Any], author: str, today: str, extra: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The collection's own field names filled from the PACKAGE (not the piece's markdown): a page collection (Body) or the Articles collection (Content). Returns the fields and plain notes."""
    p = package.get("payload") or {}
    faq = [i for i in p.get("faq") or [] if isinstance(i, dict) and i.get("q") and i.get("a")]
    notes: list[str] = []
    if "Body" in channel.required:
        fields: dict[str, Any] = {"Title": p["title"], "Slug": p["slug"], "Body": p["body_html"], "Meta title": p.get("meta_title") or p["title"], "Meta description": p.get("meta_description") or "", "Author": p.get("author") or author, "Published date": today}
        if extra.get("competitor"):
            fields["Competitor"] = extra["competitor"]
        if extra.get("account") and "Account" in available:
            fields["Account"] = extra["account"]
        if "FAQ" in available and faq:
            fields["FAQ"] = _faq_html(faq)
        elif "FAQ" in available:
            notes.append("The package has no FAQ, so the FAQ field was left empty.")
        return fields, notes
    fields = {"Title": p["title"], "Slug": p["slug"], "Date": today, "Content": p["body_html"], "Meta Title": p.get("meta_title") or p["title"], "Meta Description": p.get("meta_description") or ""}
    for n, item in enumerate(faq[:MAX_FAQ], start=1):
        if f"FAQ Question {n}" in available and f"FAQ Answer {n}" in available:
            fields[f"FAQ Question {n}"], fields[f"FAQ Answer {n}"] = item["q"], item["a"]
    if len(faq) > MAX_FAQ:
        notes.append(f"Only the first {MAX_FAQ} FAQ questions went to Framer.")
    return fields, notes


def _need(package: dict[str, Any]) -> None:
    p = package.get("payload") or {}
    if gone := [words for key, words in LIMITS if not str(p.get(key) or "").strip()]:
        raise ToolSaysNo(f"The package has no {' and '.join(gone)}, so nothing was put in Framer.")
    if str(p["slug"]).strip("/") == TEST_SLUG:
        raise ToolSaysNo("That address belongs to the Framer test item, so nothing was put in Framer. Give the page its own address.")


async def _write(call: Any, piece: Piece, row: Row, channel: Channel, package: dict[str, Any]) -> Outcome:
    _need(package)
    p = package["payload"]
    collection = await _collection(call, channel)
    available = collection["fields"]
    extra: dict[str, Any] = dict((row.details or {}))
    if channel.needs_account and piece.account_id:
        from gtm.modules.content import account_pages  # noqa: PLC0415

        extra["account"] = await account_pages.name_of(call.session, piece.account_id)
    fields, notes = fields_for(channel, available, package, await _author(call.session, piece), call.now.date().isoformat(), extra)
    details = row.details or {}
    item = await _asking(call.client.find_item(collection["id"], str(piece.id)))  # by CRM id: the same item is written again, never a second one
    if item is not None and not item.get("draft"):
        raise ToolSaysNo(NOT_A_DRAFT)
    if item is not None and details.get("sent_slug") and item.get("title") is not None and (item.get("title"), item.get("slug")) != (details.get("sent_title"), details.get("sent_slug")):
        raise ToolSaysNo(EDITED)
    saved = await _asking(call.client.upsert_draft(collection["id"], str(piece.id), {k: v for k, v in fields.items() if k in available}))
    after = await _asking(call.client.find_item(collection["id"], str(piece.id)))  # read it back: it must still be a draft
    still = after is not None and bool(after.get("draft"))
    sent = {"collection_id": collection["id"], "sent_title": fields["Title"], "sent_slug": fields["Slug"], "framer": "draft" if still else "not a draft after the write", "source": "package", "written_at": call.now.isoformat(), "notes": notes}
    return Outcome(state="staged", external_id=str(saved["id"]), note=None if still else "The words were written, but the item is NOT a draft in Framer now. Open it in Framer and set it back to draft before the site is published.", details=sent)


def view_of(row: Row | None, package: dict[str, Any] | None, piece: Piece, may: bool) -> dict[str, Any]:
    """What the Publish screen shows for a Framer piece: its state in Framer, the item id, whether the button shows and its words."""
    drafted = row is not None and row.state == "staged" and bool(row.external_id) and (row.details or {}).get("source") == "package"
    live = piece.status == "posted"
    return {"state": "live" if live else ("draft" if drafted else "none"), "item_id": row.external_id if drafted else None, "words": DRAFT_WORDS if drafted and not live else None,
            "ready": package is not None, "can_put": bool(may and package is not None and piece.status == "approved"), "again": drafted, "ask": ASK}


async def put_draft(session: AsyncSession, actor: Any, piece: Piece, *, confirmed: bool, client: Any = None, now: datetime | None = None) -> Row:
    """A person's press. Raises ``Conflict`` / ``Forbidden`` / ``NotConnected`` / ``ToolSaysNo`` with plain words; the caller turns them into a message. Adds History."""
    if not confirmed:
        raise Conflict(NOT_CONFIRMED)
    if piece.status != "approved":
        raise Conflict("Only an approved piece can be put in Framer.")
    adapter = for_piece(piece)
    if adapter is None or adapter.slot not in BY_SLOT:
        raise Conflict(NOT_FRAMER)
    if not (actor.is_admin or actor.user_id == piece.author_id):
        raise Forbidden("Only its author or an admin can put it in Framer.")
    package = await package_of(session, piece.id)
    if package is None:
        raise Conflict(NO_PACKAGE)
    found = await flow.adapter_on(session, piece)
    if found is None:
        raise NotConnected("Framer is not connected, or this page's Framer slot is switched off, in Settings.")
    now = now or utc_now_naive()
    adapter, slot = found
    row = await flow.row_of(session, piece.id)
    if row is None:
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=adapter.slot, state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
        await session.flush()
    call = await flow._call(session, adapter, slot, piece, now, client, actor)  # noqa: SLF001
    row.acted_by_id, row.acted_at = actor.user_id, now
    await flow.apply(session, piece, row, await _write(call, piece, row, BY_SLOT[adapter.slot], package), now, actor.user_id)
    session.add(Event(piece_id=piece.id, kind="publish_details", by_id=actor.user_id, body=f"{DRAFT_WORDS}: the packaged page was written to Framer (item {row.external_id}). Nothing is live; a person makes it live in Framer.", created_at=now))
    return row
