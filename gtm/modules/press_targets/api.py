"""Press targets (Marketing): the analyst and press list with status, owner and last contact, history on every change, filters, CSV export and a CSV import with a dry run. Nothing is sent, drafted or posted."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.press_targets import csv_io, service
from gtm.modules.press_targets.models import PressTargetRecord as Target
from gtm.modules.press_targets.schemas import Kind, PitchPieceRef, PressImportResult, PressTarget, PressTargetChange, PressTargetCreate, PressTargetEvent, Status
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/press-targets", tags=["press-targets"])


async def _list(session: DbSession, actor, status, kind, owner_id, outlet, q, mine, include_archived) -> list[PressTarget]:
    service.require_marketing(actor)
    query = service.filtered(select(Target), status=status, kind=kind, owner_id=owner_id, outlet=outlet, q=q, mine_id=actor.user_id if mine else None, include_archived=include_archived)
    return await service.items(session, list((await session.scalars(query)).all()))


@router.get("", response_model=list[PressTarget])
async def list_press_targets(session: DbSession, actor: CurrentActor, status: Status | None = None, kind: Kind | None = None, owner_id: uuid.UUID | None = None,
                             outlet: Annotated[str | None, Query(max_length=200)] = None, q: Annotated[str | None, Query(max_length=200)] = None, mine: bool = False, include_archived: bool = False) -> list[PressTarget]:  # fmt: skip
    """The list by outlet then name. Filter by status, kind, owner, outlet (part of the name) or search name, outlet and notes. Archived rows only with include_archived."""
    return await _list(session, actor, status, kind, owner_id, outlet, q, mine, include_archived)


@router.get("/export", response_class=Response)
async def export_press_targets(session: DbSession, actor: CurrentActor, status: Status | None = None, kind: Kind | None = None, owner_id: uuid.UUID | None = None,
                               outlet: Annotated[str | None, Query(max_length=200)] = None, q: Annotated[str | None, Query(max_length=200)] = None, mine: bool = False) -> Response:  # fmt: skip
    """The same list (same filters) as a CSV file that the import can read back."""
    rows = await _list(session, actor, status, kind, owner_id, outlet, q, mine, False)
    return Response(await csv_io.export_csv(session, rows), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="press-targets.csv"'})


@router.get("/pitch-pieces", response_model=list[PitchPieceRef])
async def list_pitch_pieces(session: DbSession, actor: CurrentActor) -> list[PitchPieceRef]:
    """Content pieces of kind pitch, for the optional link on a target. Read only."""
    service.require_marketing(actor)
    rows = (await session.execute(select(ContentPieceRecord.id, ContentPieceRecord.title, ContentPieceRecord.status).where(ContentPieceRecord.kind == "pitch").order_by(ContentPieceRecord.created_at.desc()).limit(200))).all()
    return [PitchPieceRef(id=r.id, title=r.title, status=r.status) for r in rows]


@router.post("/import", response_model=PressImportResult)
async def import_press_targets(session: DbSession, actor: CurrentActor, file: UploadFile = File(...), dry_run: bool = True) -> PressImportResult:
    """Load a list from CSV (columns: name, outlet, kind, status, owner, last_contact, notes). A DRY RUN unless dry_run=false: it reports each row as create, skip (already on the list) or refuse (with the reason). Only 'create' rows are written; existing rows are never changed."""
    service.require_marketing(actor)
    return await csv_io.run_import(session, actor, await file.read(csv_io.MAX_BYTES + 1), dry_run=dry_run)


@router.post("", response_model=PressTarget, status_code=201)
async def create_press_target(body: PressTargetCreate, session: DbSession, actor: CurrentActor) -> PressTarget:
    service.require_marketing(actor)
    name, outlet = service.tidy(body.name), service.tidy(body.outlet)
    if not name or not outlet:
        raise Unprocessable("Both a name and an outlet are needed.")
    service.refuse_clash(await service.find_match(session, name, outlet))
    owner = body.owner_id or actor.user_id
    await service.need_user(session, owner)
    if body.content_piece_id:
        await service.need_pitch_piece(session, body.content_piece_id)
    service.check_date(body.last_contact_on)
    now = utc_now_naive()
    target = Target(id=uuid.uuid4(), name=name, outlet=outlet, kind=body.kind, status=body.status, owner_id=owner, last_contact_on=body.last_contact_on, notes=service.tidy_notes(body.notes),
                    content_piece_id=body.content_piece_id, created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    if body.last_contact_on:
        target.last_contact_set_by_id, target.last_contact_set_at = actor.user_id, now
    session.add(target)
    await session.flush()
    await service.note(session, target.id, "created", actor.user_id, f"Added: {name} at {outlet}, {service.LABEL[body.status]}")
    await session.commit()
    return (await service.items(session, [target]))[0]


@router.get("/{target_id}/history", response_model=list[PressTargetEvent])
async def press_target_history(target_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[PressTargetEvent]:
    """Every change to the target, newest first, with who made it."""
    service.require_marketing(actor)
    await service.get(session, target_id)
    return await service.history(session, target_id)


@router.patch("/{target_id}", response_model=PressTarget)
async def change_press_target(target_id: uuid.UUID, body: PressTargetChange, session: DbSession, actor: CurrentActor) -> PressTarget:
    """Change a target; any Marketing person may, and each change is a history line. Setting the last contact records who set it. An archived target must be restored first."""
    service.require_marketing(actor)
    target = await service.get(session, target_id)
    if target.archived_at:
        raise Conflict("That target is archived. Restore it first.")
    sent = body.model_dump(exclude_unset=True)
    for key in ("name", "outlet", "kind", "status"):
        if key in sent and not sent[key]:
            raise Unprocessable("That can't be empty.")
    for key in ("name", "outlet"):
        if key in sent:
            sent[key] = service.tidy(sent[key])
    if "notes" in sent:
        sent["notes"] = service.tidy_notes(sent["notes"])
    if sent.get("owner_id"):
        await service.need_user(session, sent["owner_id"])
    if sent.get("content_piece_id"):
        await service.need_pitch_piece(session, sent["content_piece_id"])
    if "last_contact_on" in sent:
        service.check_date(sent["last_contact_on"])
    if "name" in sent or "outlet" in sent:
        service.refuse_clash(await service.find_match(session, sent.get("name") or target.name, sent.get("outlet") or target.outlet, except_id=target.id))
    lines: list[tuple[str, str]] = []
    for field, value in sent.items():
        line = await service.describe_change(session, target, field, value)
        if line is None:
            continue
        lines.append(line)
        setattr(target, field, value)
        if field == "last_contact_on":
            target.last_contact_set_by_id, target.last_contact_set_at = (actor.user_id, utc_now_naive()) if value else (None, None)
    if lines:
        target.updated_at = utc_now_naive()
        for kind, text in lines:
            await service.note(session, target.id, kind, actor.user_id, text)
    await session.commit()
    return (await service.items(session, [target]))[0]


@router.delete("/{target_id}", response_model=PressTarget)
async def archive_press_target(target_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PressTarget:
    """Take a target off the list. It is archived, not deleted: its history stays and it can be restored."""
    service.require_marketing(actor)
    target = await service.get(session, target_id)
    if target.archived_at is None:
        target.archived_at, target.archived_by_id, target.updated_at = utc_now_naive(), actor.user_id, utc_now_naive()
        await service.note(session, target.id, "archived", actor.user_id, "Taken off the list")
        await session.commit()
    return (await service.items(session, [target]))[0]


@router.post("/{target_id}/restore", response_model=PressTarget)
async def restore_press_target(target_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PressTarget:
    """Put an archived target back, unless the same name and outlet was added meanwhile."""
    service.require_marketing(actor)
    target = await service.get(session, target_id)
    if target.archived_at is not None:
        service.refuse_clash(await service.find_match(session, target.name, target.outlet, except_id=target.id))
        target.archived_at, target.archived_by_id, target.updated_at = None, None, utc_now_naive()
        await service.note(session, target.id, "restored", actor.user_id, "Put back on the list")
        await session.commit()
    return (await service.items(session, [target]))[0]
