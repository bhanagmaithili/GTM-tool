"""Partner directories and marketplaces: /marketing/directories. Marketing only. Nothing is posted or sent from here; a person lists us and says where."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.directories import referrals, service
from gtm.modules.directories.models import DirectoryListingRecord as Listing
from gtm.modules.directories.schemas import (
    DirectoryListing,
    DirectoryListingChange,
    DirectoryListingCreate,
    DirectoryListingDetail,
    DirectoryMarkPosted,
    DirectoryReferrals,
    ListingStatus,
    Side,
)
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing/directories", tags=["directories"])


@router.get("", response_model=list[DirectoryListing])
async def list_directory_listings(
    session: DbSession, actor: CurrentActor, status: ListingStatus | None = None, side: Side | None = None, mine: bool = False,
    include_archived: Annotated[bool, Query(description="Also the archived rows.")] = False,
) -> list[DirectoryListing]:  # fmt: skip
    """Every directory and marketplace, by name. 'mine' keeps the ones you own."""
    service.require_marketing(actor)
    query = select(Listing).order_by(Listing.name, Listing.id).limit(1000)
    if not include_archived:
        query = query.where(Listing.archived.is_(False))
    for column, value in ((Listing.status, status), (Listing.side, side)):
        if value:
            query = query.where(column == value)
    if mine:
        query = query.where(Listing.owner_id == actor.user_id)
    return await service.items(session, list((await session.scalars(query)).all()))


@router.get("/referrals", response_model=DirectoryReferrals)
async def get_directory_referrals(session: DbSession, actor: CurrentActor, days: Annotated[int, Query(ge=1, le=365)] = 30) -> DirectoryReferrals:
    """Leads and website sessions per listing over the last days, read from the tracked links' utm values (leads) and the metric store (sessions). The Control panel reads this."""
    service.require_marketing(actor)
    return await referrals.read(session, days)


@router.post("", response_model=DirectoryListingDetail, status_code=201)
async def create_directory_listing(body: DirectoryListingCreate, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """Add a directory. Its tracked link's values are made with it; the link itself appears once it has a destination page."""
    service.require_marketing(actor)
    name = service.tidy(body.name)
    if not name:
        raise Unprocessable("Give the directory a name.")
    owner = body.owner_id or actor.user_id
    await service.need_user(session, owner)
    if body.status == "posted":
        raise Unprocessable("Add it first, then Mark as posted with the address it is live at.")
    now = utc_now_naive()
    row = Listing(id=uuid.uuid4(), name=name, listing_url=service.web_link(body.listing_url, "The listing address"), destination_url=service.web_link(body.destination_url, "The destination page"),
                  side=body.side, owner_id=owner, status=body.status, notes=service.tidy(body.notes), created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(row)
    await session.flush()
    await service.ensure_asset(session, row, actor.user_id)
    await service.log(session, row, actor.user_id, "created", f"Added {name}.")
    await session.commit()
    return await service.detail(session, row)


@router.get("/{listing_id}", response_model=DirectoryListingDetail)
async def get_directory_listing(listing_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    service.require_marketing(actor)
    return await service.detail(session, await service.get(session, listing_id))


@router.patch("/{listing_id}", response_model=DirectoryListingDetail)
async def change_directory_listing(listing_id: uuid.UUID, body: DirectoryListingChange, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """Change a listing; every change is a line in its history."""
    service.require_marketing(actor)
    row = await service.get(session, listing_id)
    sent = body.model_dump(exclude_unset=True)
    said: list[str] = []
    if "name" in sent:
        name = service.tidy(sent["name"])
        if not name:
            raise Unprocessable("A directory needs a name.")
        if name != row.name:
            said.append(f"name {row.name} -> {name}")
            row.name = name
    for field, what in (("listing_url", "The listing address"), ("destination_url", "The destination page")):
        if field in sent:
            link = service.web_link(sent[field], what)
            if link != getattr(row, field):
                said.append(f"{field.replace('_', ' ')} changed")
                setattr(row, field, link)
    if "side" in sent and sent["side"] is not None and sent["side"] != row.side:
        said.append(f"side {row.side} -> {sent['side']}")
        row.side = sent["side"]
    if "owner_id" in sent and sent["owner_id"] != row.owner_id:
        if sent["owner_id"]:
            await service.need_user(session, sent["owner_id"])
        said.append("owner changed")
        row.owner_id = sent["owner_id"]
    if "notes" in sent and service.tidy(sent["notes"]) != row.notes:
        row.notes = service.tidy(sent["notes"])
        said.append("notes changed")
    if row.asset_id or row.listing_url:
        await service.ensure_asset(session, row, actor.user_id)
    new_status = sent.get("status")
    if new_status and new_status != row.status:
        if new_status == "posted":
            await service.set_posted(session, row, None, actor.user_id, "by hand")  # the same path as Mark as posted, so a piece is posted and the Measure task follows
        else:
            said.append(f"status {row.status} -> {new_status}")
            row.status = new_status
    if sent.get("archived") is not None and sent["archived"] != row.archived:
        row.archived = sent["archived"]
        said.append("archived" if row.archived else "brought back")
    if said:
        await service.log(session, row, actor.user_id, "changed", "; ".join(said))
    await session.commit()
    return await service.detail(session, row)


@router.delete("/{listing_id}", response_model=DirectoryListingDetail)
async def archive_directory_listing(listing_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """Remove a listing from the list. It is archived, not deleted: its history and tracked link stay, and 'archived: false' on a change brings it back."""
    service.require_marketing(actor)
    row = await service.get(session, listing_id)
    if not row.archived:
        row.archived = True
        await service.log(session, row, actor.user_id, "changed", "archived")
    await session.commit()
    return await service.detail(session, row)


@router.post("/{listing_id}/mark-posted", response_model=DirectoryListingDetail)
async def mark_directory_listing_posted(listing_id: uuid.UUID, body: DirectoryMarkPosted, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """After you listed us: say where. The address is required. When the listing's content piece is approved it is marked posted too, so its Measure task follows."""
    service.require_marketing(actor)
    row = await service.get(session, listing_id)
    await service.set_posted(session, row, body.url, actor.user_id, "by hand")
    await session.commit()
    return await service.detail(session, row)


@router.post("/{listing_id}/piece", response_model=DirectoryListingDetail, status_code=201)
async def make_directory_listing_piece(listing_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """Make the listing's content piece (kind listing, a draft) so it goes through the listing approval chain in Review & send. The chain itself is set in Approval settings."""
    service.require_marketing(actor)
    row = await service.get(session, listing_id)
    await service.make_piece(session, actor, row)
    await session.commit()
    return await service.detail(session, row)


@router.put("/{listing_id}/piece/{piece_id}", response_model=DirectoryListingDetail)
async def link_directory_listing_piece(listing_id: uuid.UUID, piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DirectoryListingDetail:
    """Link an existing content piece of kind listing to this row."""
    service.require_marketing(actor)
    row = await service.get(session, listing_id)
    await service.link_piece(session, actor, row, piece_id)
    await session.commit()
    return await service.detail(session, row)
