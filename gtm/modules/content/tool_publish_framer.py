"""Publish to a tool, Framer (the website): an approved page becomes a DRAFT item in the website's Framer CMS collection, and a person makes it live in Framer.

On final approval the CRM writes one item (found again by its CRM ID, so sending again updates the same item and never makes a second). The item is always a draft: this adapter's client
has no publish, deploy or make-live call. While the item is still a draft in Framer, its author or an admin can press "Update the Framer draft" to write the piece's current words into that same item. The hourly check and Refresh status read the item and the public page: the piece turns Live only when the item is no longer a draft AND the page
at its address answers and carries the page's own title. Live is "first seen live by the check" (Framer does not say when the person clicked), and the card says so. Staging only until
Rakesh gives his word for more. It adds no tracking to the links and changes none of the approved words; only their form (HTML) changes. No key is kept here, shown or logged.
"""
from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.integrations.framer import TEST_SLUG, Framer
from gtm.integrations.framer_media import FramerMedia
from gtm.modules.content import account_pages, draft_text, image_push, live_asset, page_html, piece_fields
from gtm.modules.content.tool_publish_framer_channels import BY_SLOT, CHANNELS, FRAMER_SLOTS, Channel
from gtm.modules.content import tool_publish as rules
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.publish import address_end
from gtm.modules.content.tool_publish import Action, Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.platform.identity import UserRecord

TOOL = "framer"
GONE = "The item is no longer in Framer. Try again makes a new one."
NOT_YET = "The item is not a draft in Framer any more, but the page isn't up on the website yet. The check looks again every hour."
UPDATE = "update_draft"
UPDATE_CONFIRM = "This writes the piece's current words into its draft item in Framer, replacing what the CRM sent before. Nothing is published."
NO_ITEM = "The item is no longer in Framer, so there is nothing to update."
NOT_A_DRAFT = "The item is not a draft in Framer any more, so the CRM left it as it is. Change a published page in Framer itself."
EDITED = "The item was changed in Framer (its title or address is not what the CRM sent), so the CRM did not overwrite it. Make the change in Framer, or set the title and address back there first."
UPDATED = "The draft in Framer now has the piece's current words."
NOT_A_DRAFT_AFTER = "The words were written, but the item is NOT a draft in Framer now. Open it in Framer and set it back to draft before the site is published; nothing more is written to it from here."


def _text(settings: dict[str, Any], name: str) -> str:
    return str(settings.get(name) or "").strip()


def _missing_settings(settings: dict[str, Any], channel: Channel) -> str | None:
    if not _text(settings, "live_page_base"):
        return f"An admin needs to set the live page address (for example {channel.live_example}) on the Framer slot."
    for name in ("live_page_base", "staging_base"):
        if _text(settings, name) and not _text(settings, name).lower().startswith("https://"):
            return f"The {name.replace('_', ' ')} on the Framer slot must start with https://."
    return None


def page_url(settings: dict[str, Any], slug: str, base: str = "live_page_base") -> str:
    """Where the page is (or will be) on the website: the slot's base address, then the page's own address end."""
    return _text(settings, base).rstrip("/") + "/" + slug.strip("/")


async def _connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> Any:
    values = await values_for(session, TOOL, ("api_key", "project_url"))
    client = Framer(values["api_key"], values["project_url"])
    if not hasattr(client, "upload_image"):
        client.upload_image = FramerMedia(values["api_key"], values["project_url"]).upload_image  # the one-image upload, only ever called when a draft has a crm-file picture
    return client


async def _asking(coro: Any) -> Any:
    """Framer's own refusals reach the piece as plain words (the helper's error text, never the key), not as an unexpected error."""
    try:
        return await coro
    except ToolError as error:
        raise ToolSaysNo(str(error)) from None


def _why_not(channel: Channel):
    async def why_not(session: AsyncSession, settings: dict[str, Any]) -> str | None:
        try:
            await values_for(session, TOOL, ("api_key", "project_url"))
        except NotConnected as error:
            return rules.words_of(error)
        return _missing_settings(settings, channel)

    return why_not


async def _collection(call: Call, channel: Channel, from_setup: str | None = None) -> dict[str, Any]:
    """The slot's collection (by name or id), with every field the CRM fills in. Anything missing or mistyped is said in plain words."""
    wanted = _text(call.settings, "collection") or from_setup or channel.collection  # the slot's own setting, else the piece channel's setup, else the built-in name
    found = next((c for c in await _asking(call.client.collections()) if wanted in (c["name"], c["id"])), None)
    if found is None:
        raise ToolSaysNo(f'There is no CMS collection called "{wanted}" in the Framer project.')
    if lacking := [name for name in channel.required if name not in found["fields"]]:
        raise ToolSaysNo(f'The Framer collection "{found["name"]}" is missing: {", ".join(lacking)}. The names must match exactly.')
    return found


async def _author(session: AsyncSession, piece: Piece) -> str:
    who = await piece_fields.byline_for_framer(session, piece) or piece.author_id  # the byline only on a new-flow channel, else the author as before
    user = await session.scalar(select(UserRecord).where(UserRecord.id == who)) if who else None
    return (user.name or user.email) if user else ""


async def _check_ready(call: Call, piece: Piece, row: Row, channel: Channel, seen: draft_text.View) -> None:
    if lacking := _missing_settings(call.settings, channel):
        raise ToolSaysNo(lacking)
    missing = [words for name, words in (("meta_title", "a meta title"), ("meta_description", "a meta description")) if not getattr(seen, name)]  # the piece's own field, else the draft's
    if missing:
        raise ToolSaysNo(f"The page still needs {' and '.join(missing)} before it goes to Framer.")
    if lacking_details := [words for name, words in channel.details if not str((row.details or {}).get(name) or "").strip()]:
        raise ToolSaysNo(f"The page still needs {' and '.join(lacking_details)} before it goes to Framer.")
    if channel.needs_account and not piece.account_id:
        raise ToolSaysNo("The page needs the account it is about (the piece's Account link) before it goes to Framer.")
    if address_end(piece) == TEST_SLUG:
        raise ToolSaysNo("That address belongs to the Framer test item, so nothing was put in Framer. Give the page its own address.")
    if not seen.text.strip():
        raise ToolSaysNo("The page has no text yet, so nothing was put in Framer.")
    if left := page_html.placeholders(seen.text):
        raise ToolSaysNo(f"The text still has a placeholder ({left[0]}), so nothing was put in Framer.")
    if claim_ids := [str(i) for i in piece.claim_ids or []]:
        from gtm.modules.competitor_claims import service as claim_rules  # a claim that was approved with the page may have expired since

        said = await claim_rules.use_check(call.session, [uuid.UUID(i) for i in claim_ids])
        if not said.ok:
            raise ToolSaysNo("Can't put it in Framer yet: " + "; ".join(said.reasons) + ".")


async def _write(call: Call, piece: Piece, row: Row, channel: Channel, seen: draft_text.View) -> Outcome:
    """Write the piece into its draft item (Framer finds it by CRM ID, so the same item is written again and never a second one) and say what was sent. Always a draft."""
    collection = await _collection(call, channel, await piece_fields.framer_collection(call.session, piece))
    extra = {**(row.details or {}), "author": await _author(call.session, piece)}
    if channel.needs_account:
        extra["account"] = await account_pages.name_of(call.session, piece.account_id)
    built = channel.build(piece.title.strip(), address_end(piece), seen.text, seen.meta_title, seen.meta_description, call.now.date(), collection["fields"], extra)
    item = await _asking(call.client.upsert_draft(collection["id"], str(piece.id), {k: v for k, v in built.fields.items() if k in collection["fields"]}))
    slug = built.fields["Slug"]
    sent: dict[str, Any] = {"collection_id": collection["id"], "sent_title": built.fields["Title"], "sent_slug": slug, "framer": "draft", "faq": built.faq}
    if built.note:
        sent["faq_note"] = built.note
    staging = _text(call.settings, "staging_base")
    link = page_url(call.settings, slug, "staging_base") if staging else str(getattr(call.client, "project_url", "") or "")
    if link:
        piece.staging_url = link
        sent["staging_url"] = link
        sent["staging_words"] = "Staging preview" if staging else "A draft in Framer: open it there"
    return Outcome(state="staged", external_id=str(item["id"]), note=None, details=sent)


async def _with_images(call: Call, piece: Piece, row: Row, seen: draft_text.View) -> tuple[draft_text.View, dict[str, str]]:
    """The pushed copy's text with each crm-file picture swapped for its Framer media address (the piece keeps its references). No picture: unchanged, nothing called."""
    text, links = await image_push.push(call.session, piece.id, seen.text, "framer", ([("framer", call.client.upload_image)] if hasattr(call.client, "upload_image") else None), (row.details or {}).get("image_links"))
    return dataclasses.replace(seen, text=text), links


async def _view(call: Call, piece: Piece, row: Row | None = None) -> draft_text.View:
    cta_text, cta_route = await piece_fields.own_cta(call.session, piece)  # only on a new-flow channel
    return draft_text.view(piece.body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug, _text(call.settings, "cta_links"), piece.kind, str(((row.details if row else None) or {}).get("competitor") or ""), cta_text, cta_route)  # the piece's own call to action wins over the draft's; a structured draft becomes the words and meta Framer needs; plain text is as it was


def _start(channel: Channel):
    async def start(call: Call, piece: Piece, row: Row) -> Outcome:
        """On final approval: one draft item in the channel's collection. An item the row already knows of is never made twice (and Framer is asked by CRM ID, so even a lost row finds its item)."""
        seen = await _view(call, piece, row)
        await _check_ready(call, piece, row, channel, seen)
        if row.external_id:
            return Outcome(state="staged")
        seen, links = await _with_images(call, piece, row, seen)
        written = await _write(call, piece, row, channel, seen)
        if links:
            written.details["image_links"] = links
        return written

    return start


def _still_a_draft(row: Row) -> bool:
    """What the last check saw: the item is a draft in Framer and nobody changed its title or address there."""
    return bool(row.external_id) and (row.details or {}).get("framer") == "draft"


def _update(channel: Channel):
    async def update(call: Call, piece: Piece, row: Row) -> Outcome:
        """A person's "Update the Framer draft": the piece's current words go into the SAME draft item. Framer is read first: an item that is gone, published or changed there is left alone and the reason is said."""
        details = row.details or {}
        collection_id = str(details.get("collection_id") or "")
        if not row.external_id or not collection_id:
            raise ToolSaysNo(NO_ITEM)
        seen = await _view(call, piece, row)
        await _check_ready(call, piece, row, channel, seen)
        item = await _asking(call.client.find_item(collection_id, str(piece.id)))
        if item is None:
            raise ToolSaysNo(NO_ITEM)
        if not item.get("draft"):
            raise ToolSaysNo(NOT_A_DRAFT)
        if item.get("title") is not None and (item.get("title"), item.get("slug")) != (details.get("sent_title"), details.get("sent_slug")):
            raise ToolSaysNo(EDITED)
        seen, links = await _with_images(call, piece, row, seen)
        written = await _write(call, piece, row, channel, seen)
        if links:
            written.details["image_links"] = links
        after = await _asking(call.client.find_item(str(written.details["collection_id"]), str(piece.id)))  # read it back: an update must leave the item a draft, and this says so loudly if Framer did not
        if after is None or not after.get("draft"):
            return Outcome(external_id=written.external_id, note=NOT_A_DRAFT_AFTER, details={**written.details, "framer": "not a draft after the update", "updated_at": call.now.isoformat()})  # the button hides: no second write
        return Outcome(external_id=written.external_id, note=UPDATED, details={**written.details, "updated_at": call.now.isoformat()})  # the row stays staged: nothing here can make a page live

    return update


async def _check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read-only. Draft in Framer: nothing. Not a draft and the page is up with its own title: live. Item gone: failed (Try again makes a new item)."""
    details = row.details or {}
    collection_id = str(details.get("collection_id") or "")
    if not row.external_id or not collection_id:
        return Outcome(state="failed", note=GONE)
    item = await _asking(call.client.find_item(collection_id, str(piece.id)))
    if item is None:
        row.external_id = None  # an Outcome can't clear it; with it gone, Try again makes a new item
        return Outcome(state="failed", note=GONE)
    if item.get("draft"):
        edited = (item.get("title"), item.get("slug")) != (details.get("sent_title"), details.get("sent_slug")) and item.get("title") is not None
        return Outcome(details={"framer": "edited in Framer" if edited else "draft"})
    slug = str(item.get("slug") or details.get("sent_slug") or address_end(piece))
    url = page_url(call.settings, slug)
    seen = await call.client.page_text(url, _text(call.settings, "live_page_base"))
    own = draft_text.view(piece.body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug)
    wanted = (own.meta_title or piece.title or "").strip().lower()
    if seen is None or seen[0] != 200 or (wanted and wanted not in seen[1].lower()):
        return Outcome(details={"framer": "waiting for the site"}, note=NOT_YET)
    return Outcome(state="live", url=url, at=None, note=None, details={"framer": "live", "live_seen_by_check": True})  # the time is when the check first saw it


async def _connected(session: AsyncSession) -> bool:
    """Is the tool's connection saved and on? While it is not, the piece is posted by hand as with the slot off (no failed row, no red panel)."""
    try:
        await values_for(session, TOOL, ("api_key", "project_url"))
    except NotConnected:
        return False
    return True


def make_adapter(channel: Channel) -> Adapter:
    """One adapter per Framer channel: its own slot (own switch and settings), its own kind and plan channel names, the same draft-only behaviour."""
    return Adapter(
        connected=_connected, slot=channel.slot, label=channel.label, kinds=(channel.kind,), channels=channel.channels, first_state="staged", connect=_connect, check=_check, start=_start(channel), why_not=_why_not(channel),
        actions=(Action(name=UPDATE, label="Update the Framer draft", states=("staged",), run=_update(channel), confirm=UPDATE_CONFIRM, fails_row=False, when=_still_a_draft),),  # the only button: it rewrites the draft item; deliberately nothing that makes a page live (a person does that in Framer)
        setting_names=("collection", "live_page_base", "staging_base", "cta_links"), detail_names=tuple(name for name, _ in channel.details), no_hand_posting=True,  # cta_links: the admin's non-secret "Link for CTA button names", read by draft_text
        words={"staged": "Draft in Framer", "live": "Live on the website", "failed": "Not in Framer"}, before_live=live_asset.before_posted, after_live=live_asset.after_posted,  # A3-3, as the Studio route does it
    )  # fmt: skip


ADAPTERS: tuple[Adapter, ...] = tuple(make_adapter(c) for c in CHANNELS)  # the registry reads this
ADAPTER = ADAPTERS[0]  # the Pillar pages adapter (kept for callers that name one)
__all__ = ["ADAPTER", "ADAPTERS", "FRAMER_SLOTS", "BY_SLOT", "make_adapter", "page_url"]
