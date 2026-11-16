"""The publish step (Marketing only): after the final approval of a page, article or comparison page, Studio's Publisher puts it on the website STAGING area; a team member deploys it in Framer; the CRM learns it is live from a check through the Studio Publisher (scheduled, plus a Refresh status button) and then runs Mark as posted.

This module is the data and the rules: which kinds, the details form, who may do what, and the allowed moves between states. It sends nothing and holds no website key (the Framer key lives in Studio only). There is no Promote here.
The calls to Studio (start, status check) are a later phase (P2) and plug into `move`, `payload` and `publish_flow`; until they exist a piece cannot leave 'none'.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.publish_schemas import PublishBlock
from gtm.modules.marketing_assets.service import slug as make_slug
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict

TARGETS_KEY = "content_publish_targets"
KINDS = ("page", "article", "comparison_page")
# none -> publishing -> staged -> live; a failure can be retried. Nothing skips staged, and live is set only by the check (publish_flow), never by a person's click. Sending again from staged = a fresh staging copy.
EDGES: dict[str, set[str]] = {
    "none": {"publishing"},
    "publishing": {"staged", "failed"},
    "staged": {"live", "publishing", "failed"},
    "live": set(),
    "failed": {"publishing"},
}
EDITABLE_STATES = ("none", "failed")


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
    return piece.publish_state == "staged" and piece.status == "approved" and actor.can("marketing_workspace")


def address_end(piece: Piece) -> str:
    return piece.publish_slug or make_slug(piece.title)


def missing(piece: Piece) -> list[str]:
    """What the person still has to fill in, in plain words (the web address ending always has a value: it follows the title)."""
    need = (("meta_title", "a meta title"), ("meta_description", "a meta description"), ("target", "the website section"))
    return [text for name, text in need if not getattr(piece, f"publish_{name}")] + ([] if address_end(piece) else ["a title to make the address from"])


async def targets(session: AsyncSession) -> list[str]:
    return [str(t) for t in ((await load_settings(session)).event_sweeps or {}).get(TARGETS_KEY) or []]


def payload(piece: Piece, stage: str) -> dict:
    """What the Studio Publisher would be sent (used by the Studio call later; nothing is sent here). stage 'stage' = put this on the staging area; 'status' = is it live yet.
    The approved text only: no customer or account name, no key."""
    out = {"piece_id": str(piece.id), "stage": stage, "idempotency_key": piece.publish_key}
    if stage == "stage":
        out.update(kind=piece.kind, channel=piece.channel, title=piece.title, slug=address_end(piece), body=piece.body, meta_title=piece.publish_meta_title,
                   meta_description=piece.publish_meta_description, target=piece.publish_target)  # fmt: skip
    return out


def new_key() -> str:
    return str(uuid.uuid4())


async def block(session: AsyncSession, actor: Actor, piece: Piece) -> PublishBlock | None:
    """The piece's publish section as the screen needs it; empty for kinds that are not published from here."""
    if not eligible(piece):
        return None
    return PublishBlock(state=piece.publish_state, slug=address_end(piece), meta_title=piece.publish_meta_title, meta_description=piece.publish_meta_description, target=piece.publish_target,
                        targets=await targets(session), missing=missing(piece), staging_url=piece.staging_url, live_url=piece.live_url, note=piece.publish_note, checked_at=piece.publish_checked_at,
                        can_edit_details=may_edit_details(actor, piece), can_refresh=may_refresh(actor, piece))  # fmt: skip
