"""Account pages (lane 2, row 28): a page about one account, as a content piece of kind account_page that carries the account link (account_id).

There is no new table: the per-account page record is the piece (account, title, status, draft text) joined to its Framer row (state, the Framer item's id, where to open the draft).
The Framer side is the "Account pages" channel in tool_publish_framer_channels: an approved page becomes a DRAFT item in the Account pages collection, found again by CRM ID, never published from here.
This module only reads. Marketing only (never Sales or Partnerships); Marketing only, partner parts HELD.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import service
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_framer_channels import ACCOUNT_PAGES
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(tags=["content"])
KIND = ACCOUNT_PAGES.kind


class AccountPageRow(BaseModel):
    piece_id: uuid.UUID
    title: str
    status: str
    account_id: uuid.UUID | None
    account_name: str | None
    has_text: bool
    framer_state: str | None  # none, staged (a draft in Framer), live, failed; None when the page has not reached Framer's slot
    framer_item_id: str | None
    framer_link: str | None  # where to open the draft (the staging address, or the Framer project)
    note: str | None


async def name_of(session: AsyncSession, account_id: uuid.UUID | None) -> str:
    """The account's name for the Framer field (empty when the link is gone)."""
    if account_id is None:
        return ""
    return str(await session.scalar(select(companies.c.name).where(companies.c.id == account_id)) or "")


async def records(session: AsyncSession, account_id: uuid.UUID | None = None) -> list[AccountPageRow]:
    """Every account page, newest first, with the account's name and what Framer holds for it. One account's pages when account_id is given."""
    query = select(Piece).where(Piece.kind == KIND).order_by(Piece.updated_at.desc(), Piece.id)
    if account_id is not None:
        query = query.where(Piece.account_id == account_id)
    pieces = list((await session.scalars(query.limit(500))).all())
    if not pieces:
        return []
    rows: dict[uuid.UUID, Row] = {r.piece_id: r for r in (await session.scalars(select(Row).where(Row.piece_id.in_([p.id for p in pieces])))).all()}
    ids = {p.account_id for p in pieces if p.account_id}
    names = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(ids)))).all()} if ids else {}
    out = []
    for piece in pieces:
        row = rows.get(piece.id)
        details: dict[str, Any] = (row.details if row else None) or {}
        out.append(AccountPageRow(
            piece_id=piece.id, title=piece.title, status=piece.status, account_id=piece.account_id, account_name=names.get(piece.account_id), has_text=bool((piece.body or "").strip()),
            framer_state=row.state if row else None, framer_item_id=row.external_id if row else None, framer_link=details.get("staging_url") or None, note=row.note if row else None,
        ))  # fmt: skip
    return out


@router.get("/account-pages", response_model=list[AccountPageRow])
async def list_account_pages(session: DbSession, actor: CurrentActor, account_id: uuid.UUID | None = None) -> list[AccountPageRow]:
    """The account pages and where each stands in Framer. Read only; Marketing only."""
    service.require_marketing(actor)
    return await records(session, account_id)
