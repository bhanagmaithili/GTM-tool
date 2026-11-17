"""Directory listings: who may do what, the tracked link, the content piece, Mark as posted, and the history. Nothing is posted or sent; a person lists us, then says where."""
from __future__ import annotations

import logging
import uuid
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, posting
from gtm.modules.content import service as content
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.directories import referrals
from gtm.modules.directories.models import DirectoryEventRecord as Event
from gtm.modules.directories.models import DirectoryListingRecord as Listing
from gtm.modules.directories.schemas import DirectoryEvent, DirectoryListing, DirectoryListingDetail, DirectoryPiece
from gtm.modules.marketing_assets import service as assets
from gtm.modules.marketing_assets.links import add_params, defaults_for
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
CHANNEL = "Partner directories"
PIECE_KIND = "listing"  # the content chain engine's kind for a listing; its chain is set in Approval settings, not here


def require_marketing(actor: Actor) -> None:
    """Every directory endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Partner directories are for the Marketing team.")


def tidy(value: str | None) -> str | None:
    return " ".join((value or "").split()) or None


def web_link(value: str | None, what: str) -> str | None:
    """A web link or nothing: no other kind of address is stored, so nothing odd is ever shown as a link."""
    url = (value or "").strip()
    if not url:
        return None
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable(f"{what} must be a web link starting with http:// or https://.")
    return url


async def get(session: AsyncSession, listing_id: uuid.UUID) -> Listing:
    row = await session.get(Listing, listing_id)
    if row is None:
        raise NotFound("That listing doesn't exist.")
    return row


async def need_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    if await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise NotFound("That person isn't a user.")


async def log(session: AsyncSession, row: Listing, by_id: uuid.UUID | None, kind: str, body: str | None = None) -> None:
    """One history line, in its own savepoint: a problem writing it never loses the change itself."""
    try:
        await session.flush()
        async with session.begin_nested():
            session.add(Event(listing_id=row.id, kind=kind, by_id=by_id, body=body, created_at=utc_now_naive()))
    except Exception:  # noqa: BLE001
        logger.exception("Directory history line %s for %s was not written", kind, row.id)
    row.updated_at = utc_now_naive()


async def ensure_asset(session: AsyncSession, row: Listing, by_id: uuid.UUID | None) -> AssetRecord:
    """The marketing asset that carries the listing's tracked link values (the existing tracked-link code reads it); made once, kept in step with the name and address."""
    asset = await session.get(AssetRecord, row.asset_id) if row.asset_id else None
    if asset is None:
        key = await assets._unique_key(session, assets.slug(f"directory {row.name}") or "directory")
        asset = AssetRecord(id=uuid.uuid4(), asset_key=key, title=f"Listing: {row.name}"[:300], kind="other", channel=CHANNEL, owner_id=row.owner_id, created_by_id=by_id,
                            utm_source=referrals.SOURCE, utm_medium=referrals.MEDIUM, utm_campaign=referrals.CAMPAIGN, utm_content=key, status="draft")  # fmt: skip
        session.add(asset)
        await session.flush()  # the asset row exists before the listing points at it (the URL check below autoflushes)
        row.asset_id = asset.id
    asset.title, asset.owner_id = f"Listing: {row.name}"[:300], row.owner_id
    if row.listing_url != asset.url:
        asset.url = await assets._check_url(session, row.listing_url, asset.id)
    await session.flush()
    return asset


def tracked_link(row: Listing, asset: AssetRecord | None) -> str | None:
    """Our page with the listing's utm values, made by the same code every asset's tracked link uses."""
    if not row.destination_url or asset is None:
        return None
    return add_params(row.destination_url, defaults_for(asset))


async def items(session: AsyncSession, rows: list[Listing]) -> list[DirectoryListing]:
    piece_ids = {r.piece_id for r in rows if r.piece_id}
    pieces = {p.id: p for p in (await session.scalars(select(Piece).where(Piece.id.in_(piece_ids)))).all()} if piece_ids else {}
    asset_ids = {r.asset_id for r in rows if r.asset_id}
    asset_rows = {a.id: a for a in (await session.scalars(select(AssetRecord).where(AssetRecord.id.in_(asset_ids)))).all()} if asset_ids else {}
    ids = {u for r in rows for u in (r.owner_id,) if u} | {p.approver_id for p in pieces.values() if p.approver_id and p.status == "in_review"}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    ref = lambda uid: PersonRef(id=uid, name=people[uid].name) if uid in people else None  # noqa: E731
    out = []
    for r in rows:
        p, a = pieces.get(r.piece_id), asset_rows.get(r.asset_id)
        piece = DirectoryPiece(id=p.id, status=p.status, step=chains.step_text(p) if p.status == "in_review" else None, waiting_on=ref(p.approver_id) if p.status == "in_review" else None, posted_at=p.posted_at) if p else None
        link = tracked_link(r, a)
        out.append(DirectoryListing(
            id=r.id, name=r.name, listing_url=r.listing_url, destination_url=r.destination_url, tracked_link=link, utm_source=a.utm_source if a else None, utm_medium=a.utm_medium if a else None,
            utm_campaign=a.utm_campaign if a else None, utm_content=(a.utm_content or a.asset_key) if a else None, side=r.side, owner=ref(r.owner_id), status=r.status, notes=r.notes,
            asset_id=r.asset_id, piece=piece, posted_at=r.posted_at, last_check_at=r.last_check_at, last_check_ok=r.last_check_ok, check_failed_at=r.check_failed_at,
            last_check_note=r.last_check_note, archived=r.archived, created_at=r.created_at, updated_at=r.updated_at))  # fmt: skip
    return out


async def detail(session: AsyncSession, row: Listing) -> DirectoryListingDetail:
    events = (await session.scalars(select(Event).where(Event.listing_id == row.id).order_by(Event.created_at, Event.id))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({e.by_id for e in events if e.by_id})))).all()} if events else {}
    shown = [DirectoryEvent(id=e.id, kind=e.kind, by=PersonRef(id=e.by_id, name=people[e.by_id].name) if e.by_id in people else None, body=e.body, created_at=e.created_at) for e in events]
    return DirectoryListingDetail(**(await items(session, [row]))[0].model_dump(), events=shown)


async def set_posted(session: AsyncSession, row: Listing, url: str | None, by_id: uuid.UUID | None, how: str) -> bool:
    """The one way a listing becomes Posted (by a person, or by a passing live check). The address is required. When the listing's content piece is approved it is marked posted through the
    ordinary Mark-as-posted code, so the S3 Measure task follows; otherwise the row and its asset are marked and the history says the piece was not. Returns True when the piece was posted."""
    link = web_link(url or row.listing_url, "The listing address")
    if link is None:
        raise Unprocessable("Give the address the listing is live at, starting with http:// or https://.")
    row.listing_url = link
    asset = await ensure_asset(session, row, by_id)
    piece = await session.get(Piece, row.piece_id) if row.piece_id else None
    posted_piece = piece is not None and piece.status == "approved"
    now = utc_now_naive()
    if posted_piece:
        await posting.apply_posted(session, by_id, piece, link, asset.id)  # one line to rebase onto marketing-train-x8, which owns apply_posted
    else:
        asset.status, asset.posted_at = "posted", asset.posted_at or now
    row.status, row.posted_at = "posted", row.posted_at or now
    note = f"Posted ({how}) at {link}."
    if piece is None:
        note += " No content piece is linked, so no Measure task follows."
    elif not posted_piece and piece.status != "posted":
        note += f" Its content piece is still {piece.status.replace('_', ' ')}, so no Measure task follows yet."
    await log(session, row, by_id, "posted", note)
    return posted_piece


async def make_piece(session: AsyncSession, actor: Actor, row: Listing) -> Piece:
    """A draft content piece of kind listing for this row (author and owner: the row's owner, else you). It goes through the approval chain set for listings in Approval settings."""
    if row.piece_id:
        raise Conflict("This listing already has a content piece.")
    author = row.owner_id or actor.user_id
    approver = await posting.standing_approver(session, PIECE_KIND)
    await content.check_approver(session, approver)
    asset = await ensure_asset(session, row, actor.user_id)
    now = utc_now_naive()
    piece = Piece(id=uuid.uuid4(), kind=PIECE_KIND, title=f"Listing: {row.name}"[:300], body=f"Listing text for {row.name}.\n", link=tracked_link(row, asset), channel=CHANNEL, status="draft", author_id=author, owner_id=author,
                  approver_id=approver, asset_id=asset.id, created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(piece)
    await session.flush()
    content.log(session, piece, actor, "created", f"From the directory listing {row.name}")
    row.piece_id = piece.id
    if row.status == "not_listed":
        row.status = "drafting"
    await log(session, row, actor.user_id, "piece_made", "Made a content piece (kind listing) to go through approval.")
    return piece


async def link_piece(session: AsyncSession, actor: Actor, row: Listing, piece_id: uuid.UUID) -> None:
    piece = await content.get(session, piece_id)
    if piece.kind != PIECE_KIND:
        raise Unprocessable("Only a content piece of kind listing can be linked here.")
    if await session.scalar(select(Listing.id).where(Listing.piece_id == piece.id, Listing.id != row.id)):
        raise Conflict("That piece already belongs to another listing.")
    row.piece_id = piece.id
    await log(session, row, actor.user_id, "piece_linked", f"Linked the content piece {piece.title}.")
