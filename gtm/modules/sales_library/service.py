"""Settings → Sales Library and Settings → Beacon facts, and what a deal-cycle run gets from each (spec 33.14 to 33.16)."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import checkable, file_id_of
from gtm.modules.library import scope
from gtm.modules.library.models import LibraryItemRecord as DataRoomItem
from gtm.modules.sales_library import parsing, sync
from gtm.modules.sales_library.models import BeaconFactsRecord, LibraryItemRecord, LibraryLogRecord, ProofPointRecord, RoiInputRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

_i = LibraryItemRecord
_p = ProofPointRecord
_f = BeaconFactsRecord
# Annie reviews sales sourcing. There's no role of her own for the spec's "Annie and admins".
EDITOR_CAPABILITIES = ("manage_sequences", "review_sales_sourcing")
FACT_CATEGORIES = ("security_compliance", "deployment", "access_model", "data_ai_handling", "company", "nameable_clients", "proof_points")
DEFAULT_FX = {"GBP_USD": 1.34}
NEVER_CLAIMED = re.compile(r"\biso[\s/-]*(iec)?[\s/-]*42001\b", re.I)


def can_edit(actor: Actor) -> bool:
    return any(actor.can(capability) for capability in EDITOR_CAPABILITIES)


def _require(actor: Actor) -> None:
    if not can_edit(actor):
        raise Forbidden("Only Annie and admins can change this.")


def _require_admin(actor: Actor) -> None:
    """The Partnerships Data room is edited only by admins (Rakesh, 15 Nov 2026), its Drive folder setting included. Sales' settings keep Annie's access."""
    if not actor.is_admin:
        raise Forbidden("Only admins can change the Partnerships Data room.")


class LibraryRow(BaseModel):
    id: str
    motion: str
    tab: str
    name: str
    use: str | None
    package: str | None
    status: str | None
    link: str | None
    audience: str | None
    link_ok: bool | None
    link_checked_at: UtcDatetime | None
    removed_at: UtcDatetime | None
    usable: bool = Field(description="A run may send this: Live or Current, with a link that opens.")


class ProofRow(BaseModel):
    id: str
    industry: str
    client: str
    use_case: str | None
    metric: str | None
    impact: str | None
    video_name: str | None
    video_link: str | None
    link_ok: bool | None
    link_checked_at: UtcDatetime | None


class LibraryLog(BaseModel):
    id: str
    kind: str
    by: PersonRef | None
    old_link: str | None
    new_link: str | None
    summary: dict[str, Any]
    at: UtcDatetime


class PartnerFolder(BaseModel):
    """The Partnerships Data room folder. A blank link means the folder sync is off."""

    link: str | None
    reader: PersonRef | None
    sync_pending: bool
    synced_at: UtcDatetime | None
    checked_at: UtcDatetime | None
    error: str | None
    summary: dict[str, Any]
    items: int = Field(description="Items the folder has made that people can see now.")


class PartnerFolderChange(BaseModel):
    link: str | None = Field(default=None, max_length=2000, description="A Google Drive folder link or ID. Blank turns the sync off.")


class LibraryPage(BaseModel):
    can_edit: bool
    master_link: str
    templates_doc: str | None
    reader: PersonRef | None
    sync_pending: bool
    last_sync_at: UtcDatetime | None
    last_sync_by: PersonRef | None
    last_summary: dict[str, Any]
    last_error: str | None
    last_checked_at: UtcDatetime | None
    last_link_check_at: UtcDatetime | None
    templates_exported_at: UtcDatetime | None
    items: list[LibraryRow]
    proof_points: list[ProofRow]
    roi_inputs: int
    broken: list[LibraryRow]
    broken_proof: list[ProofRow]
    log: list[LibraryLog]
    partner_folder: PartnerFolder


class LibraryChange(BaseModel):
    master_link: str = Field(min_length=1, max_length=2000)
    templates_doc: str | None = Field(default=None, max_length=2000)


class Fact(BaseModel):
    category: str
    claim: str = Field(min_length=1, max_length=2000)
    source: str | None = Field(default=None, max_length=2000)


class FactsChange(BaseModel):
    facts: list[Fact] = Field(max_length=500)
    fx: dict[str, float] = Field(default_factory=dict)
    note: str = Field(min_length=1, max_length=2000)


class FactsVersion(BaseModel):
    version: int
    note: str | None
    by: PersonRef | None
    at: UtcDatetime | None
    count: int


class FactsPage(BaseModel):
    can_edit: bool
    categories: list[str]
    version: int
    facts: list[Fact]
    fx: dict[str, float]
    versions: list[FactsVersion]


def _ok(link_ok: bool | None, url: str | None) -> bool | None:
    """What the last check found, unless the link can't be checked from here (a published Google Form): then nothing's known."""
    return link_ok if checkable(url) else None


def usable(row: LibraryItemRecord) -> bool:
    return row.removed_at is None and bool(row.link) and parsing.is_live(row.status) and _ok(row.link_ok, row.link) is not False


async def _people(session: AsyncSession, ids: set[Any]) -> dict[Any, str]:
    ids = {value for value in ids if value}
    if not ids:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all())


def _ref(user_id: Any, names: dict[Any, str]) -> PersonRef | None:
    return PersonRef(id=user_id, name=names.get(user_id, "Former teammate")) if user_id else None


def _row(row: LibraryItemRecord) -> LibraryRow:
    return LibraryRow(id=str(row.id), motion=row.motion, tab=row.tab, name=row.name, use=row.use, package=row.package, status=row.status, link=row.link, audience=row.audience, link_ok=_ok(row.link_ok, row.link), link_checked_at=row.link_checked_at, removed_at=row.removed_at, usable=usable(row))


def _proof(row: ProofPointRecord) -> ProofRow:
    return ProofRow(id=str(row.id), industry=row.industry, client=row.client, use_case=row.use_case, metric=row.metric, impact=row.impact, video_name=row.video_name, video_link=row.video_link, link_ok=_ok(row.link_ok, row.video_link), link_checked_at=row.link_checked_at)


async def page(session: AsyncSession, actor: Actor) -> LibraryPage:
    settings = await sync.settings_of(session)
    items = (await session.scalars(select(_i).order_by(_i.motion, _i.row))).all()
    proof = (await session.scalars(select(_p).where(_p.removed_at.is_(None)).order_by(_p.industry, _p.client))).all()
    log = (await session.scalars(select(LibraryLogRecord).order_by(LibraryLogRecord.created_at.desc()).limit(30))).all()
    names = await _people(session, {settings.reader_id, settings.partner_folder_reader_id, settings.last_sync_by_id, *(row.by_id for row in log)})
    live = [row for row in items if row.removed_at is None]
    return LibraryPage(
        can_edit=can_edit(actor), master_link=settings.master_link, templates_doc=settings.templates_doc, reader=_ref(settings.reader_id, names), sync_pending=settings.sync_requested_at is not None,
        last_sync_at=settings.last_sync_at, last_sync_by=_ref(settings.last_sync_by_id, names), last_summary=settings.last_summary or {}, last_error=settings.last_error, last_checked_at=settings.last_checked_at,
        last_link_check_at=settings.last_link_check_at, templates_exported_at=settings.templates_exported_at, items=[_row(row) for row in live], proof_points=[_proof(row) for row in proof],
        roi_inputs=await session.scalar(select(func.count()).select_from(RoiInputRecord)) or 0, broken=[_row(row) for row in live if _ok(row.link_ok, row.link) is False], broken_proof=[_proof(row) for row in proof if _ok(row.link_ok, row.video_link) is False],
        log=[LibraryLog(id=str(row.id), kind=row.kind, by=_ref(row.by_id, names), old_link=row.old_link, new_link=row.new_link, summary=row.summary or {}, at=row.created_at) for row in log],
        partner_folder=PartnerFolder(
            link=settings.partner_folder_link, reader=_ref(settings.partner_folder_reader_id, names), sync_pending=settings.partner_folder_sync_requested_at is not None,
            synced_at=settings.partner_folder_synced_at, checked_at=settings.partner_folder_checked_at, error=settings.partner_folder_error, summary=settings.partner_folder_summary or {},
            items=await session.scalar(select(func.count()).select_from(DataRoomItem).where(DataRoomItem.source == "drive", DataRoomItem.removed_at.is_(None))) or 0,
        ),
    )  # fmt: skip


async def change(session: AsyncSession, actor: Actor, body: LibraryChange, now: datetime) -> LibraryPage:
    """Moving to a new library is a change of link, and it's logged. The new sheet gets read straight away."""
    _require(actor)
    link = body.master_link.strip()
    if file_id_of(link) is None:
        raise Unprocessable("That isn't a Google Sheet link or ID.")
    if body.templates_doc and file_id_of(body.templates_doc.strip()) is None:
        raise Unprocessable("The Templates doc isn't a Google Doc link or ID.")
    settings = await sync.settings_of(session)
    if link != settings.master_link:
        session.add(LibraryLogRecord(kind="link", by_id=actor.user_id, old_link=settings.master_link, new_link=link, summary={}, created_at=now))
        settings.master_link, settings.modified_times = link, {}
        settings.sync_requested_at, settings.sync_requested_by_id = now, actor.user_id
    if (body.templates_doc or None) != settings.templates_doc:
        settings.templates_doc = (body.templates_doc or "").strip() or None
        settings.templates_export_pending = bool(settings.templates_doc)
    settings.reader_id = actor.user_id
    await session.commit()
    return await page(session, actor)


async def request_sync(session: AsyncSession, actor: Actor, now: datetime) -> LibraryPage:
    _require(actor)
    settings = await sync.settings_of(session)
    settings.sync_requested_at, settings.sync_requested_by_id, settings.reader_id = now, actor.user_id, actor.user_id
    await session.commit()
    return await page(session, actor)


async def change_partner_folder(session: AsyncSession, actor: Actor, body: PartnerFolderChange, now: datetime) -> LibraryPage:
    """Set, change or clear the Partnerships folder. A new folder is read at once with the editor's Google access; clearing it turns the sync off and leaves the items as they are."""
    _require_admin(actor)
    link = (body.link or "").strip() or None
    if link and file_id_of(link) is None:
        raise Unprocessable("That isn't a Google Drive folder link or ID.")
    settings = await sync.settings_of(session)
    if link != settings.partner_folder_link:
        session.add(LibraryLogRecord(kind="folder", by_id=actor.user_id, old_link=settings.partner_folder_link, new_link=link, summary={}, created_at=now))
        settings.partner_folder_link, settings.partner_folder_error, settings.partner_folder_summary = link, None, {}
        settings.partner_folder_reader_id = actor.user_id if link else None
        settings.partner_folder_sync_requested_at = now if link else None
    await session.commit()
    return await page(session, actor)


async def request_partner_folder_sync(session: AsyncSession, actor: Actor, now: datetime) -> LibraryPage:
    _require_admin(actor)
    settings = await sync.settings_of(session)
    if not settings.partner_folder_link:
        raise Unprocessable("Paste the Partnerships folder first.")
    settings.partner_folder_sync_requested_at, settings.partner_folder_reader_id = now, actor.user_id
    await session.commit()
    return await page(session, actor)


# What goes to a run (spec 33.15 and 33.16).


# Partnerships' collateral (46.10): the sheet's tab for M3 and M5, or the one named Partners.
PARTNER_MOTIONS = scope.PARTNER_MOTIONS


async def for_run(session: AsyncSession, motion: str | None, *, partner: bool = False) -> list[dict[str, Any]]:
    """Only the rows this run needs: its motion, Live or Current, with a link, both audiences. A partner run reads only
    Partnerships' tab, and a sales run never does (Rakesh, 3 Nov: no sales collateral to a partner, nor the other way)."""
    query = select(_i).where(_i.removed_at.is_(None), _i.link.is_not(None))
    query = query.where(_i.motion.in_(PARTNER_MOTIONS) if partner else _i.motion.not_in(PARTNER_MOTIONS))
    if motion:
        query = query.where(_i.motion == motion)
    return [{"name": row.name, "use": row.use, "package": row.package, "status": row.status, "link": row.link, "audience": row.audience, "motion": row.motion} for row in (await session.scalars(query)).all() if usable(row)]


async def partner_for_run(session: AsyncSession) -> dict[str, Any]:
    """What a partner agent run gets (46.12): the workspace, and Partnerships' own tab (the sheet's "Partner"), whose rows
    count once approved. No Beacon facts or proof points: those are sales' (Claude's partner agents, 4 Nov)."""
    return {"workspace": "partner", "sales_library": await for_run(session, None, partner=True), "beacon_facts": [], "proof_points": []}


async def proof_for_run(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (await session.scalars(select(_p).where(_p.removed_at.is_(None)))).all()
    return [{"industry": row.industry, "client": row.client, "use_case": row.use_case, "metric": row.metric, "impact": row.impact, "video_name": row.video_name, "video_link": row.video_link} for row in rows if _ok(row.link_ok, row.video_link) is not False]


async def known_links(session: AsyncSession) -> tuple[dict[str, LibraryItemRecord], dict[str, ProofPointRecord]]:
    items = (await session.scalars(select(_i).where(_i.removed_at.is_(None), _i.link.is_not(None)))).all()
    proof = (await session.scalars(select(_p).where(_p.removed_at.is_(None), _p.video_link.is_not(None)))).all()
    return {row.link: row for row in items}, {row.video_link: row for row in proof}


async def roi_inputs(session: AsyncSession, template_link: str | None = None) -> list[RoiInputRecord]:
    query = select(RoiInputRecord)
    if template_link:
        query = query.where(RoiInputRecord.template_link == template_link)
    return list((await session.scalars(query)).all())


# Beacon facts.


async def latest_facts(session: AsyncSession) -> BeaconFactsRecord | None:
    return await session.scalar(select(_f).order_by(_f.version.desc()).limit(1))


async def facts_for_run(session: AsyncSession) -> tuple[list[dict[str, Any]], dict[str, float]]:
    row = await latest_facts(session)
    return (list(row.facts or []), dict(row.fx or {})) if row is not None else ([], dict(DEFAULT_FX))


async def facts_page(session: AsyncSession, actor: Actor) -> FactsPage:
    rows = (await session.scalars(select(_f).order_by(_f.version.desc()).limit(50))).all()
    names = await _people(session, {row.created_by_id for row in rows})
    current = rows[0] if rows else None
    return FactsPage(
        can_edit=can_edit(actor), categories=list(FACT_CATEGORIES), version=current.version if current else 0, facts=[Fact(**fact) for fact in (current.facts if current else [])], fx=dict(current.fx) if current else dict(DEFAULT_FX),
        versions=[FactsVersion(version=row.version, note=row.note, by=_ref(row.created_by_id, names), at=row.created_at, count=len(row.facts or [])) for row in rows],
    )  # fmt: skip


async def save_facts(session: AsyncSession, actor: Actor, body: FactsChange, now: datetime) -> FactsPage:
    """Every save is a new version, like a prompt."""
    _require(actor)
    if any(fact.category not in FACT_CATEGORIES for fact in body.facts):
        raise Unprocessable("That isn't one of the fact categories.")
    if any(NEVER_CLAIMED.search(f"{fact.claim} {fact.source or ''}") for fact in body.facts):
        raise Unprocessable("Beacon doesn't hold ISO 42001, so it can't be listed.")
    if any(rate <= 0 for rate in body.fx.values()):
        raise Unprocessable("An exchange rate has to be more than zero.")
    latest = await latest_facts(session)
    session.add(_f(version=(latest.version if latest else 0) + 1, facts=[fact.model_dump() for fact in body.facts], fx=body.fx, note=body.note.strip(), created_by_id=actor.user_id, created_at=now))
    await session.commit()
    return await facts_page(session, actor)
