"""Publish to a tool, Framer (the website): an approved page becomes a DRAFT item in the website's Framer CMS collection, and a person makes it live in Framer.

On final approval the CRM writes one item (found again by its CRM ID, so sending again updates the same item and never makes a second). The item is always a draft: this adapter's client
has no publish, deploy or make-live call. The hourly check and Refresh status read the item and the public page: the piece turns Live only when the item is no longer a draft AND the page
at its address answers and carries the page's own title. Live is "first seen live by the check" (Framer does not say when the person clicked), and the card says so. Staging only until
Rakesh gives his word for more. It adds no tracking to the links and changes none of the approved words; only their form (HTML) changes. No key is kept here, shown or logged.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.framer import TEST_SLUG, Framer, missing_fields
from gtm.modules.content import live_asset, page_html
from gtm.modules.content import tool_publish as rules
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.publish import address_end
from gtm.modules.content.tool_publish import Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.platform.identity import UserRecord

SLOT = "marketing.framer_publish"
TOOL = "framer"
DEFAULT_COLLECTION = "Pillar pages"
NEEDED = {"live_page_base": "the live page address (for example https://www.beacon.li/pillar/)"}
GONE = "The item is no longer in Framer. Try again makes a new one."
NOT_YET = "The item is not a draft in Framer any more, but the page isn't up on the website yet. The check looks again every hour."


def _text(settings: dict[str, Any], name: str) -> str:
    return str(settings.get(name) or "").strip()


def _missing_settings(settings: dict[str, Any]) -> str | None:
    lacking = [words for name, words in NEEDED.items() if not _text(settings, name)]
    if lacking:
        return f"An admin needs to set {', '.join(lacking)} on the Framer slot."
    for name in ("live_page_base", "staging_base"):
        if _text(settings, name) and not _text(settings, name).lower().startswith("https://"):
            return f"The {name.replace('_', ' ')} on the Framer slot must start with https://."
    return None


def page_url(settings: dict[str, Any], slug: str, base: str = "live_page_base") -> str:
    """Where the page is (or will be) on the website: the slot's base address, then the page's own address end."""
    return _text(settings, base).rstrip("/") + "/" + slug.strip("/")


async def _connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> Any:
    values = await values_for(session, TOOL, ("api_key", "project_url"))
    return Framer(values["api_key"], values["project_url"])


async def _why_not(session: AsyncSession, settings: dict[str, Any]) -> str | None:
    try:
        await values_for(session, TOOL, ("api_key", "project_url"))
    except NotConnected as error:
        return rules.words_of(error)
    return _missing_settings(settings)


async def _collection(call: Call) -> dict[str, Any]:
    """The slot's collection (by name or id), with every field the CRM fills in. Anything missing or mistyped is said in plain words."""
    wanted = _text(call.settings, "collection") or DEFAULT_COLLECTION
    found = next((c for c in await call.client.collections() if wanted in (c["name"], c["id"])), None)
    if found is None:
        raise ToolSaysNo(f'There is no CMS collection called "{wanted}" in the Framer project.')
    if lacking := missing_fields(found["fields"]):
        raise ToolSaysNo(f'The Framer collection "{found["name"]}" is missing: {", ".join(lacking)}. The names must match exactly.')
    return found


async def _author(session: AsyncSession, piece: Piece) -> str:
    user = await session.scalar(select(UserRecord).where(UserRecord.id == piece.author_id)) if piece.author_id else None
    return (user.name or user.email) if user else ""


async def _fields(call: Call, piece: Piece, available: list[str]) -> tuple[dict[str, Any], str]:
    """The item's fields by their exact Framer names, only those the collection has, and what happened to the FAQ ("filled", "empty" or "no field").
    A "## FAQ" section in the text goes into the FAQ field and out of the Body; with none, FAQ stays empty."""
    body, faq = page_html.split_faq(piece.body or "") if "FAQ" in available else (piece.body or "", "")
    fields: dict[str, Any] = {
        "Title": piece.title.strip(), "Slug": address_end(piece), "Body": page_html.render(body),
        "Meta title": piece.publish_meta_title, "Meta description": piece.publish_meta_description, "Author": await _author(call.session, piece),
        "Published date": call.now.date().isoformat(),
    }  # fmt: skip
    if "FAQ" not in available:
        return fields, "no field"
    if not faq:
        return fields, "empty"
    fields["FAQ"] = page_html.render(faq)
    return fields, "filled"


async def _check_ready(call: Call, piece: Piece) -> None:
    if lacking := _missing_settings(call.settings):
        raise ToolSaysNo(lacking)
    missing = [words for name, words in (("meta_title", "a meta title"), ("meta_description", "a meta description")) if not getattr(piece, f"publish_{name}")]
    if missing:
        raise ToolSaysNo(f"The page still needs {' and '.join(missing)} before it goes to Framer.")
    if address_end(piece) == TEST_SLUG:
        raise ToolSaysNo("That address belongs to the Framer test item, so nothing was put in Framer. Give the page its own address.")
    if not (piece.body or "").strip():
        raise ToolSaysNo("The page has no text yet, so nothing was put in Framer.")
    if left := page_html.placeholders(piece.body or ""):
        raise ToolSaysNo(f"The text still has a placeholder ({left[0]}), so nothing was put in Framer.")
    if claim_ids := [str(i) for i in piece.claim_ids or []]:
        from gtm.modules.competitor_claims import service as claim_rules  # a claim that was approved with the page may have expired since

        said = await claim_rules.use_check(call.session, [uuid.UUID(i) for i in claim_ids])
        if not said.ok:
            raise ToolSaysNo("Can't put it in Framer yet: " + "; ".join(said.reasons) + ".")


async def _start(call: Call, piece: Piece, row: Row) -> Outcome:
    """On final approval: one draft item in the collection. An item the row already knows of is never made twice (and Framer is asked by CRM ID, so even a lost row finds its item)."""
    await _check_ready(call, piece)
    if row.external_id:
        return Outcome(state="staged")
    collection = await _collection(call)
    fields, faq = await _fields(call, piece, collection["fields"])
    item = await call.client.upsert_draft(collection["id"], str(piece.id), {k: v for k, v in fields.items() if k in collection["fields"]})
    sent: dict[str, Any] = {"collection_id": collection["id"], "sent_title": fields["Title"], "sent_slug": fields["Slug"], "framer": "draft", "faq": faq}
    if faq == "empty":
        sent["faq_note"] = "The text has no ## FAQ section, so the FAQ field was left empty."
    staging = _text(call.settings, "staging_base")
    link = page_url(call.settings, fields["Slug"], "staging_base") if staging else str(getattr(call.client, "project_url", "") or "")
    if link:
        piece.staging_url = link
        sent["staging_url"] = link
        sent["staging_words"] = "Staging preview" if staging else "A draft in Framer: open it there"
    return Outcome(state="staged", external_id=str(item["id"]), note=None, details=sent)


async def _check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read-only. Draft in Framer: nothing. Not a draft and the page is up with its own title: live. Item gone: failed (Try again makes a new one)."""
    details = row.details or {}
    collection_id = str(details.get("collection_id") or "")
    if not row.external_id or not collection_id:
        return Outcome(state="failed", note=GONE)
    item = await call.client.find_item(collection_id, str(piece.id))
    if item is None:
        row.external_id = None  # an Outcome can't clear it; with it gone, Try again makes a new item
        return Outcome(state="failed", note=GONE)
    if item.get("draft"):
        edited = (item.get("title"), item.get("slug")) != (details.get("sent_title"), details.get("sent_slug")) and item.get("title") is not None
        return Outcome(details={"framer": "edited in Framer" if edited else "draft"})
    slug = str(item.get("slug") or details.get("sent_slug") or address_end(piece))
    url = page_url(call.settings, slug)
    seen = await call.client.page_text(url, _text(call.settings, "live_page_base"))
    wanted = (piece.publish_meta_title or piece.title or "").strip().lower()
    if seen is None or seen[0] != 200 or (wanted and wanted not in seen[1].lower()):
        return Outcome(details={"framer": "waiting for the site"}, note=NOT_YET)
    return Outcome(state="live", url=url, at=None, note=None, details={"framer": "live", "live_seen_by_check": True})  # the time is when the check first saw it


ADAPTER = Adapter(
    slot=SLOT, label="Framer (website)", kinds=("page",), first_state="staged", connect=_connect, check=_check, start=_start, why_not=_why_not,
    actions=(),  # deliberately nothing that makes a page live: a person does that in Framer
    setting_names=("collection", "live_page_base", "staging_base"), detail_names=(), no_hand_posting=True,
    words={"staged": "Draft in Framer", "live": "Live on the website", "failed": "Not in Framer"}, before_live=live_asset.before_posted, after_live=live_asset.after_posted,  # A3-3, as the Studio route does it
)  # fmt: skip
