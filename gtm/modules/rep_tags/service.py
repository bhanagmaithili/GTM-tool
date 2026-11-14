"""Tags: who sees one, applying and removing it, and what a record carries.

A person's tags are their own links plus their account's links, minus their exclusions. Nothing is copied, so a person who joins a tagged account
carries its tags at once, and taking the tag off the account takes it off everyone who still carried it through the account.
"""
from __future__ import annotations

import uuid
from typing import NamedTuple

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.rep_tags.models import TagExclusionRecord, TagLinkRecord, TagRecord
from gtm.modules.rep_tags.schemas import ApplyIn, Applied, ApplyPreview, Removed, TagOn, TagRead, Targets, TagsOn
from gtm.platform.auth import Actor
from gtm.platform import workspace
from gtm.platform.errors import Conflict, Forbidden, NotFound
from gtm.platform.identity import UserRecord

L, X, T = TagLinkRecord, TagExclusionRecord, TagRecord


def visible(actor: Actor):
    """Mine, or shared with the team, in the workspace being worked in. Never anyone else's private tag."""
    return and_(or_(T.owner_id == actor.user_id, T.shared.is_(True)), workspace.mine(T.workspace))


def _editable(tag: TagRecord, actor: Actor) -> bool:
    return tag.owner_id == actor.user_id or (actor.is_admin and tag.shared)


async def _tag(session: AsyncSession, actor: Actor, tag_id: uuid.UUID, *, edit: bool = False) -> TagRecord:
    tag = await session.scalar(select(T).where(T.id == tag_id, visible(actor)))
    if tag is None:
        raise NotFound("That tag isn't there.")
    if edit and not _editable(tag, actor):
        raise Forbidden("Only the tag's owner changes it.")
    return tag


async def listing(session: AsyncSession, actor: Actor) -> list[TagRead]:
    accounts = select(L.tag_id, func.count().label("n")).where(L.company_id.is_not(None)).group_by(L.tag_id).subquery()
    people = select(L.tag_id, func.count().label("n")).where(L.contact_id.is_not(None)).group_by(L.tag_id).subquery()
    rows = (await session.execute(
        select(T, UserRecord.name, func.coalesce(accounts.c.n, 0), func.coalesce(people.c.n, 0)).join(UserRecord, UserRecord.id == T.owner_id)
        .outerjoin(accounts, accounts.c.tag_id == T.id).outerjoin(people, people.c.tag_id == T.id).where(visible(actor)).order_by(func.lower(T.name)))).all()  # fmt: skip
    return [TagRead(id=t.id, name=t.name, shared=t.shared, mine=t.owner_id == actor.user_id, owner=None if t.owner_id == actor.user_id else owner, accounts=a, people=p) for t, owner, a, p in rows]


async def _same_name(session: AsyncSession, actor: Actor, name: str, *, besides: uuid.UUID | None = None) -> None:
    taken = select(T.id).where(T.owner_id == actor.user_id, func.lower(T.name) == name.lower(), workspace.mine(T.workspace))
    if besides:
        taken = taken.where(T.id != besides)
    if await session.scalar(taken):
        raise Conflict("You already have a tag with that name.")


async def create(session: AsyncSession, actor: Actor, name: str, shared: bool) -> TagRead:
    name = " ".join(name.split())
    await _same_name(session, actor, name)
    session.add(T(id=uuid.uuid4(), owner_id=actor.user_id, name=name, shared=shared, workspace=workspace.current(session)))
    await session.commit()
    return next(tag for tag in await listing(session, actor) if tag.mine and tag.name == name)


async def update(session: AsyncSession, actor: Actor, tag_id: uuid.UUID, name: str | None, shared: bool | None) -> TagRead:
    tag = await _tag(session, actor, tag_id, edit=True)
    if name is not None:
        name = " ".join(name.split())
        await _same_name(session, actor, name, besides=tag.id)
        tag.name = name
    if shared is not None:
        tag.shared = shared
    await session.commit()
    return next(t for t in await listing(session, actor) if t.id == tag.id)


async def delete_tag(session: AsyncSession, actor: Actor, tag_id: uuid.UUID) -> None:
    tag = await _tag(session, actor, tag_id, edit=True)
    await session.delete(tag)
    await session.commit()


def _people_of(company_ids: list[uuid.UUID]):
    return select(ProspectRecord.id).where(ProspectRecord.company_id.in_(company_ids))


async def preview(session: AsyncSession, actor: Actor, tag_id: uuid.UUID, body: Targets) -> ApplyPreview:
    tag = await _tag(session, actor, tag_id)
    ids = list(dict.fromkeys(body.account_ids))
    if not ids:
        return ApplyPreview(accounts=0, already_tagged=0, people_excluded=0)
    already = await session.scalar(select(func.count()).where(L.tag_id == tag.id, L.company_id.in_(ids)))
    excluded = await session.scalar(select(func.count()).where(X.tag_id == tag.id, X.contact_id.in_(_people_of(ids))))
    return ApplyPreview(accounts=len(ids), already_tagged=already or 0, people_excluded=excluded or 0)


async def apply(session: AsyncSession, actor: Actor, tag_id: uuid.UUID, body: ApplyIn) -> Applied:
    tag = await _tag(session, actor, tag_id)  # a shared tag is the team's to put on records; only its owner renames or deletes it
    accounts, people = list(dict.fromkeys(body.account_ids)), list(dict.fromkeys(body.prospect_ids))
    added = already = cleared = 0
    if accounts:
        have = set((await session.scalars(select(L.company_id).where(L.tag_id == tag.id, L.company_id.in_(accounts)))).all())
        fresh = [c for c in accounts if c not in have]
        if fresh:
            await session.execute(insert(L).values([{"id": uuid.uuid4(), "tag_id": tag.id, "company_id": c, "created_by": actor.user_id} for c in fresh]).on_conflict_do_nothing())
        added, already = len(fresh), len(have)
        if body.include_excluded:
            cleared += (await session.execute(delete(X).where(X.tag_id == tag.id, X.contact_id.in_(_people_of(accounts))))).rowcount or 0
    if people:
        have_p = set((await session.scalars(select(L.contact_id).where(L.tag_id == tag.id, L.contact_id.in_(people)))).all())
        fresh_p = [c for c in people if c not in have_p]
        if fresh_p:
            await session.execute(insert(L).values([{"id": uuid.uuid4(), "tag_id": tag.id, "contact_id": c, "created_by": actor.user_id} for c in fresh_p]).on_conflict_do_nothing())
        added, already = added + len(fresh_p), already + len(have_p)
        # Tagging a person on purpose puts them back, whatever was said before.
        cleared += (await session.execute(delete(X).where(X.tag_id == tag.id, X.contact_id.in_(people)))).rowcount or 0
    await session.commit()
    return Applied(added=added, already=already, cleared_exclusions=cleared)


async def remove(session: AsyncSession, actor: Actor, tag_id: uuid.UUID, body: Targets) -> Removed:
    tag = await _tag(session, actor, tag_id)
    accounts, people = list(dict.fromkeys(body.account_ids)), list(dict.fromkeys(body.prospect_ids))
    removed = excluded = 0
    if accounts:
        # The exclusions stay, so putting the tag back on the account can ask about them.
        removed += (await session.execute(delete(L).where(L.tag_id == tag.id, L.company_id.in_(accounts)))).rowcount or 0
    if people:
        removed += (await session.execute(delete(L).where(L.tag_id == tag.id, L.contact_id.in_(people)))).rowcount or 0
        # One who carries it only through their account comes off it alone.
        through = select(ProspectRecord.id).where(ProspectRecord.id.in_(people), ProspectRecord.company_id.in_(select(L.company_id).where(L.tag_id == tag.id, L.company_id.is_not(None))))
        rows = [{"tag_id": tag.id, "contact_id": c} for c in (await session.scalars(through)).all()]
        if rows:
            result = await session.execute(insert(X).values(rows).on_conflict_do_nothing())
            excluded = result.rowcount or 0
    await session.commit()
    return Removed(removed=removed, excluded=excluded)


class Viewer(NamedTuple):
    """Just who is looking: all a tag's visibility needs."""

    user_id: uuid.UUID


async def names_on(session: AsyncSession, viewer: uuid.UUID, account_ids=(), prospect_ids=()) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, str]]:
    """For an export: each account's and person's tag names, "; " apart, only tags the viewer may see (their own, or shared)."""
    on = await tags_on(session, Viewer(viewer), Targets(account_ids=list(account_ids), prospect_ids=list(prospect_ids)))  # type: ignore[arg-type]
    return ({uuid.UUID(k): "; ".join(t.name for t in v) for k, v in on.accounts.items()}, {uuid.UUID(k): "; ".join(t.name for t in v) for k, v in on.prospects.items()})


async def tags_on(session: AsyncSession, actor: Actor, body: Targets) -> TagsOn:
    out = TagsOn(accounts={str(a): [] for a in body.account_ids}, prospects={str(p): [] for p in body.prospect_ids})

    def row(tag: TagRecord, inherited: bool) -> TagOn:
        return TagOn(tag_id=tag.id, name=tag.name, shared=tag.shared, mine=tag.owner_id == actor.user_id, inherited=inherited)

    if body.account_ids:
        for tag, company in (await session.execute(select(T, L.company_id).join(L, L.tag_id == T.id).where(L.company_id.in_(body.account_ids), visible(actor)).order_by(func.lower(T.name)))).all():
            out.accounts[str(company)].append(row(tag, False))
    if body.prospect_ids:
        direct = await session.execute(select(T, L.contact_id).join(L, L.tag_id == T.id).where(L.contact_id.in_(body.prospect_ids), visible(actor)))
        seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for tag, contact in direct.all():
            out.prospects[str(contact)].append(row(tag, False))
            seen.add((tag.id, contact))
        via = await session.execute(
            select(T, ProspectRecord.id).join(L, L.tag_id == T.id).join(ProspectRecord, ProspectRecord.company_id == L.company_id)
            .outerjoin(X, (X.tag_id == T.id) & (X.contact_id == ProspectRecord.id)).where(ProspectRecord.id.in_(body.prospect_ids), X.tag_id.is_(None), visible(actor)))  # fmt: skip
        for tag, contact in via.all():
            if (tag.id, contact) not in seen:
                out.prospects[str(contact)].append(row(tag, True))
        for tags in out.prospects.values():
            tags.sort(key=lambda t: t.name.lower())
    return out
