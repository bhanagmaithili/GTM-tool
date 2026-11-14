"""Rep tags: mine and the team's shared ones, and putting them on accounts and people."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from gtm.modules.rep_tags import service
from gtm.modules.rep_tags.schemas import ApplyIn, Applied, ApplyPreview, Removed, TagIn, TagPatch, TagRead, TagsOn, TagsOnIn, Targets
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get("", response_model=list[TagRead])
async def list_tags(session: DbSession, actor: CurrentActor) -> list[TagRead]:
    """My tags and the team's shared ones. Someone else's private tag is never here."""
    return await service.listing(session, actor)


@router.post("", response_model=TagRead, status_code=201)
async def create_tag(body: TagIn, session: DbSession, actor: CurrentActor) -> TagRead:
    return await service.create(session, actor, body.name, body.shared)


@router.post("/on", response_model=TagsOn)
async def get_tags_on(body: TagsOnIn, session: DbSession, actor: CurrentActor) -> TagsOn:
    """The tags the picked accounts and people carry (a person also carries their account's, marked inherited), as far as the viewer may see them."""
    return await service.tags_on(session, actor, body)


@router.patch("/{tag_id}", response_model=TagRead)
async def update_tag(tag_id: uuid.UUID, body: TagPatch, session: DbSession, actor: CurrentActor) -> TagRead:
    return await service.update(session, actor, tag_id, body.name, body.shared)


@router.delete("/{tag_id}", status_code=204)
async def delete_tag(tag_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await service.delete_tag(session, actor, tag_id)
    return Response(status_code=204)


@router.post("/{tag_id}/preview", response_model=ApplyPreview)
async def preview_apply(tag_id: uuid.UUID, body: Targets, session: DbSession, actor: CurrentActor) -> ApplyPreview:
    """Before tagging accounts: how many already carry it, and how many people were taken off it before (so the rep can choose)."""
    return await service.preview(session, actor, tag_id, body)


@router.post("/{tag_id}/apply", response_model=Applied)
async def apply_tag(tag_id: uuid.UUID, body: ApplyIn, session: DbSession, actor: CurrentActor) -> Applied:
    return await service.apply(session, actor, tag_id, body)


@router.post("/{tag_id}/remove", response_model=Removed)
async def remove_tag(tag_id: uuid.UUID, body: Targets, session: DbSession, actor: CurrentActor) -> Removed:
    """Off accounts (and so everyone carrying it through them), or off people: one who only carried it through their account comes off it alone."""
    return await service.remove(session, actor, tag_id, body)
