"""The publish step (Marketing only): after the final approval of a page, article or comparison page, Studio's Publisher puts it on the website STAGING area; a team member deploys it in Framer; the CRM learns it is live from a check through the Studio Publisher (hourly, plus a Refresh status button on the piece and the list) and then runs Mark as posted. There is no manual Mark as posted for a piece with a website section.

This module is the data and the rules: which kinds, the details form, who may do what, and the allowed moves between states. It sends nothing and holds no website key (the Framer key lives in Studio only). There is no Promote here.
The calls to Studio (start, status check) are a later phase (P2) and plug into `move`, `payload` and `publish_flow`; until they exist a piece cannot leave 'none'.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import draft_text, publish_audit
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.publish_schemas import PublishBlock
from gtm.modules.content.tool_publish_framer_channels import FRAMER_SLOTS  # the CRM's own Framer routes (one slot per channel); while any is on, the Studio route below is off
from gtm.modules.content.tool_publish_models import PublishSlotRecord
from gtm.modules.marketing_assets.service import slug as make_slug
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict

TARGETS_KEY = "content_publish_targets"  # [{name, collection}]: the website sections an admin allows, each with the website CMS collection its pieces go to
SLOT = "marketing.content_publish"  # the Studio Publisher's slot (a webhook, seeded OFF); stages 'publish' (put it on staging) and 'status' (is it live yet)
KINDS = ("page", "article", "comparison_page")
# none -> publishing -> staged -> live; a failure can be retried. Nothing skips staged, and live is set only by the check (publish_flow), never by a person's click. Sending again from staged = a fresh staging copy.
# The check may find the staged copy edited or removed in the website: both are shown on the piece and the list, neither is the end (it can be sent again, or the check can see it staged again).
EDGES: dict[str, set[str]] = {
    "none": {"publishing"},
    "publishing": {"staged", "failed"},
    "staged": {"live", "publishing", "failed", "edited", "removed"},
    "edited": {"staged", "live", "publishing", "failed", "removed"},
    "removed": {"staged", "publishing"},
    "live": set(),
    "failed": {"publishing"},
}
EDITABLE_STATES = ("none", "failed")
CHECKED_STATES = ("staged", "edited")  # what the hourly check and Refresh status ask about


def eligible(piece: Piece) -> bool:
    return piece.kind in KINDS


def move(piece: Piece, to: str) -> None:
    """Change the publish state along an allowed edge only; anything else is refused (nothing skips the staging copy, and nothing leaves live)."""
    if to not in EDGES.get(piece.publish_state, set()):
        raise Conflict(f"That can't be done while the piece is {piece.publish_state.replace('_', ' ')} on the website.")
    piece.publish_state = to


def may_edit_details(actor: Actor, piece: Piece) -> bool:
    return (actor.is_admin or actor.user_id == piece.author_id) and piece.publish_state in EDITABLE_STATES and piece.status != "posted"


def may_refresh(actor: Actor, piece: Piece) -> bool:
    """Refresh status: any Marketing user may ask whether a staged piece is live (it only reads; the website is never changed from here)."""
    return piece.publish_state in CHECKED_STATES and piece.status == "approved" and actor.can("marketing_workspace")


SENDABLE_STATES = ("none", "failed", "staged", "edited", "removed")  # where 'Send to website' is offered (from staged, edited or removed it makes a fresh staging copy)


def may_send(actor: Actor, piece: Piece) -> bool:
    """Send to website: the author, the piece's approver or an admin, for an approved piece that goes to the website, once its details are filled in. Nothing goes live from here: it only puts the approved text on the staging area."""
    who = actor.is_admin or actor.user_id in (piece.author_id, piece.approver_id)
    return who and eligible(piece) and piece.status == "approved" and bool(piece.publish_target) and not missing(piece) and piece.publish_state in SENDABLE_STATES and actor.can("marketing_workspace")


def by_check_only(piece: Piece) -> bool:
    """A piece with a website section goes live through the website check, which then marks it posted: there is no manual Mark as posted for it (clear the section to post by hand)."""
    return eligible(piece) and bool(piece.publish_target)


async def slot_on(session: AsyncSession) -> bool:
    """The Publisher's slot is on and has its webhook (an admin pastes it in Settings, Agents & Workflows). Until then the checks do nothing."""
    if await session.scalar(select(PublishSlotRecord.key).where(PublishSlotRecord.key.in_(FRAMER_SLOTS), PublishSlotRecord.enabled.is_(True)).limit(1)) is not None:
        return False  # one path for pages: while any Framer slot is on, the Studio route is not offered
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot is not None and slot.ready


def _seen(piece: Piece) -> draft_text.View:
    """The piece's meta and address as they read: its own field, else the agent's draft's (a structured draft keeps them inside the body)."""
    return draft_text.view(piece.body, piece.publish_meta_title, piece.publish_meta_description, piece.publish_slug)


def address_end(piece: Piece) -> str:
    return _seen(piece).slug or make_slug(piece.title)


def missing(piece: Piece) -> list[str]:
    """What the person still has to fill in, in plain words (the web address ending always has a value: it follows the title)."""
    need = (("meta_title", "a meta title"), ("meta_description", "a meta description"), ("target", "the website section"))
    seen = _seen(piece)
    return [text for name, text in need if not (getattr(seen, name) if name != "target" else piece.publish_target)] + ([] if address_end(piece) else ["a title to make the address from"])


async def target_items(session: AsyncSession) -> list[dict[str, str]]:
    """The allowed sections with their website collections (a plain name stored by an earlier version reads as a section with no collection yet)."""
    out = []
    for item in ((await load_settings(session)).event_sweeps or {}).get(TARGETS_KEY) or []:
        out.append({"name": str(item.get("name", "")), "collection": str(item.get("collection") or "")} if isinstance(item, dict) else {"name": str(item), "collection": ""})
    return out


async def targets(session: AsyncSession) -> list[str]:
    return [t["name"] for t in await target_items(session)]


async def collection_of(session: AsyncSession, target: str | None) -> str:
    return next((t["collection"] for t in await target_items(session) if t["name"] == target), "")


def payload(piece: Piece, stage: str, collection: str = "") -> dict:
    """What the Studio Publisher is sent (nothing is sent here). stage 'publish' = put this on the website staging area (in the section's CMS collection); 'status' = is it live yet.
    The approved text only: no customer or account name, no key."""
    out = {"piece_id": str(piece.id), "stage": stage, "idempotency_key": piece.publish_key}
    if stage == "publish":
        out.update(kind=piece.kind, channel=piece.channel, title=piece.title, slug=address_end(piece), body=piece.body, meta_title=piece.publish_meta_title,
                   meta_description=piece.publish_meta_description, target=piece.publish_target, collection=collection)  # fmt: skip
    if piece.framer_item_id:
        out["framer_item_id"] = piece.framer_item_id  # sending again updates the same website item; the status check asks about it
    return out


def new_key() -> str:
    return str(uuid.uuid4())


async def block(session: AsyncSession, actor: Actor, piece: Piece) -> PublishBlock | None:
    """The piece's publish section as the screen needs it; empty for kinds that are not published from here."""
    if not eligible(piece):
        return None
    checked = piece.publish_state in CHECKED_STATES
    verdict = await publish_audit.gate(session, piece) if checked else None
    return PublishBlock(state=piece.publish_state, slug=address_end(piece), meta_title=_seen(piece).meta_title or None, meta_description=_seen(piece).meta_description or None, target=piece.publish_target,
                        targets=await targets(session), missing=missing(piece), staging_url=piece.staging_url, live_url=piece.live_url, note=piece.publish_note, checked_at=piece.publish_checked_at, by_check_only=by_check_only(piece),
                        can_edit_details=may_edit_details(actor, piece), can_refresh=may_refresh(actor, piece), can_send=may_send(actor, piece) and await slot_on(session),
                        blocked=verdict.blockers if verdict else [], gate=verdict.status if verdict else "none", gate_reason=verdict.reason if verdict else None)  # fmt: skip
