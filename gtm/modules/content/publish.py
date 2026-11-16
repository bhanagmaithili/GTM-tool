"""The publish step (Marketing only): after the final approval of a page, article or comparison page, a website preview and then, on one click by a person, the live page.

This module is the data and the rules: which kinds, the details form, who may do what, and the allowed moves between states. It sends nothing and holds no website key.
The call to Studio (preview, then promote) is a later phase and plugs into `move` and `payload`; until it exists a piece cannot leave 'none'.
Framer facts the later phases rely on: a preview publish makes a deployment (an id and hostnames) of the whole project; Promote deploys exactly that deployment, so the id is kept on the piece.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.publish_schemas import PublishBlock
from gtm.modules.marketing_assets.service import slug as make_slug
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

TARGETS_KEY = "content_publish_targets"
KINDS = ("page", "article", "comparison_page")
# none -> publishing -> preview_ready -> promoting -> live; a failure can be retried from where it failed. Nothing skips preview_ready; live is the end.
EDGES: dict[str, set[str]] = {
    "none": {"publishing"},
    "publishing": {"preview_ready", "failed"},
    "preview_ready": {"promoting", "publishing"},  # publishing again = a fresh preview (a new deployment), the old one is dropped
    "promoting": {"live", "failed"},
    "live": set(),
    "failed": {"publishing", "promoting"},  # promoting again only with a deployment id
}
EDITABLE_STATES = ("none", "failed")


def eligible(piece: Piece) -> bool:
    return piece.kind in KINDS


def move(piece: Piece, to: str) -> None:
    """Change the publish state along an allowed edge only; anything else is refused (nothing skips the preview, and nothing leaves live)."""
    if to not in EDGES.get(piece.publish_state, set()):
        raise Conflict(f"That can't be done while the piece is {piece.publish_state.replace('_', ' ')} on the website.")
    if to == "promoting" and not piece.deployment_id:
        raise Conflict("There is no preview to put live: send it to the website preview first.")
    piece.publish_state = to


def may_edit_details(actor: Actor, piece: Piece) -> bool:
    return (actor.is_admin or actor.user_id == piece.author_id) and piece.publish_state in EDITABLE_STATES and piece.status != "posted"


def may_promote(actor: Actor, piece: Piece) -> bool:
    """Its approver or an admin, never its author unless an admin; only once a preview is ready."""
    if piece.status != "approved" or piece.publish_state != "preview_ready":
        return False
    return actor.is_admin or (actor.user_id == piece.approver_id and actor.user_id != piece.author_id)


def address_end(piece: Piece) -> str:
    return piece.publish_slug or make_slug(piece.title)


def missing(piece: Piece) -> list[str]:
    """What the person still has to fill in, in plain words (the web address ending always has a value: it follows the title)."""
    need = (("meta_title", "a meta title"), ("meta_description", "a meta description"), ("target", "the website section"))
    return [text for name, text in need if not getattr(piece, f"publish_{name}")] + ([] if address_end(piece) else ["a title to make the address from"])


async def targets(session: AsyncSession) -> list[str]:
    return [str(t) for t in ((await load_settings(session)).event_sweeps or {}).get(TARGETS_KEY) or []]


def payload(piece: Piece, stage: str) -> dict:
    """What the website step would be sent for this piece (used by the Studio call later; nothing is sent here). The approved text only: no customer or account name, no key."""
    out = {"piece_id": str(piece.id), "stage": stage, "kind": piece.kind, "channel": piece.channel, "title": piece.title, "slug": address_end(piece), "body": piece.body,
           "meta_title": piece.publish_meta_title, "meta_description": piece.publish_meta_description, "target": piece.publish_target, "idempotency_key": piece.publish_key}  # fmt: skip
    if stage == "promote":  # carries the preview's deployment and the body again, so a promote still works if the website has no per-piece preview that stays valid
        out.update(deployment_id=piece.deployment_id, preview_url=piece.preview_url)
    return out


def new_key() -> str:
    return str(uuid.uuid4())


async def block(session: AsyncSession, actor: Actor, piece: Piece) -> PublishBlock | None:
    """The piece's publish section as the screen needs it; empty for kinds that are not published from here."""
    if not eligible(piece):
        return None
    who = await session.get(UserRecord, piece.promoted_by_id) if piece.promoted_by_id else None
    return PublishBlock(state=piece.publish_state, slug=address_end(piece), meta_title=piece.publish_meta_title, meta_description=piece.publish_meta_description, target=piece.publish_target,
                        targets=await targets(session), missing=missing(piece), preview_url=piece.preview_url, live_url=piece.live_url, note=piece.publish_note,
                        promoted_by=PersonRef(id=who.id, name=who.name) if who else None, promoted_at=piece.promoted_at, can_edit_details=may_edit_details(actor, piece),
                        can_promote=may_promote(actor, piece))  # fmt: skip
