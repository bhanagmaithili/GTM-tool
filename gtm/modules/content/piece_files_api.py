"""Files on a piece (slice E3): upload, list, download, remove, choose the cover, and how much space the files take. Marketing only; new-flow pieces only. Nothing here posts or sends anything.

Anyone in the Marketing workspace who can open the piece can list and download its files (through this authenticated route only: no public address exists).
Adding, removing and choosing the cover is for the piece's author or an admin, until the piece is posted.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import Response
from fastapi.routing import APIRoute
from sqlalchemy import select

from gtm.modules.content import piece_fields, piece_files, service
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import CoverChange, FilesUsage, PieceFile, PieceFiles
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, problem_response
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

router = APIRouter(tags=["content"])  # included by gtm.modules.content.api before its /{piece_id} routes
_SLACK = 64 * 1024  # a multipart upload's own framing on top of the file


def _may_change(actor: Actor, piece: Piece) -> bool:
    return service.may_edit(actor, piece) and piece.status != "posted"


async def _new_flow_piece(session: DbSession, actor: Actor, piece_id: uuid.UUID) -> Piece:
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    if piece_fields.record_of(await piece_fields.records(session), piece.channel) is None:
        raise Conflict(piece_files.NOT_ON_FLOW)
    return piece


async def _read(session: DbSession, actor: Actor, piece: Piece) -> PieceFiles:
    rows = await piece_files.listing(session, piece.id)
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({r.uploaded_by_id for r in rows if r.uploaded_by_id})))).all()} if rows else {}
    items = [PieceFile(id=r.id, name=r.name, content_type=r.content_type, kind=r.kind, size=r.size, uploaded_by=PersonRef(id=people[r.uploaded_by_id].id, name=people[r.uploaded_by_id].name) if r.uploaded_by_id in people else None, uploaded_at=r.uploaded_at,
                       is_cover=piece.cover_file_id == r.id, url=f"/api/v2/content-pieces/{piece.id}/files/{r.id}") for r in rows]
    return PieceFiles(files=items, max_bytes=piece_files.MAX_BYTES, max_files=piece_files.MAX_FILES, can_change=_may_change(actor, piece))


@router.get("/files/usage", response_model=FilesUsage)
async def get_piece_files_usage(session: DbSession, actor: CurrentActor) -> FilesUsage:
    """How many files the pieces hold and how many bytes they take, so growth is visible. Marketing admins only."""
    service.require_marketing(actor)
    if not is_marketing_admin(actor):
        raise Forbidden("The files total is for marketing admins.")
    n, pieces, total = await piece_files.usage(session)
    return FilesUsage(files=n, pieces=pieces, bytes=total, max_bytes=piece_files.MAX_BYTES, max_files=piece_files.MAX_FILES)


@router.get("/{piece_id}/files", response_model=PieceFiles)
async def list_piece_files(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PieceFiles:
    piece = await _new_flow_piece(session, actor, piece_id)
    return await _read(session, actor, piece)


def _refuse_before_parsing(request: Request) -> Response | None:
    """The size of the request is read from its header alone, before FastAPI parses (and spools) the multipart body. No Content-Length (a chunked body) is refused too, because it cannot be checked.
    This runs before the handler's own sign-in check, so an oversize request is refused with only what the screen already says (the 5 MB limit); a normal-size request without a sign-in still gets 401/403 from the handler."""
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        return problem_response(411, "Size needed", "The upload has to say how big it is. Please try again from the piece page.")
    if int(declared) > piece_files.MAX_BYTES + _SLACK:
        return problem_response(413, "File too big", piece_files.TOO_BIG)
    return None


class _SizeGuardedRoute(APIRoute):
    """Used by the upload route only: the size check above runs first."""

    def get_route_handler(self):  # type: ignore[no-untyped-def]
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            return _refuse_before_parsing(request) or await handler(request)

        return guarded


# Size guards, outer to inner: outer guard: frontend nginx client_max_body_size 50M; edge not verified; this guard is the first real cap (_SizeGuardedRoute: 413 over the limit, 411 without a Content-Length, before the body is parsed).
# The bounded read below is the second guard. (Deploy note: /data/bus/inbox/crm-agent/20261121-deploy-INGRESS-BODY-LIMIT.md; uvicorn has no body limit.)
# This is a comment, not the docstring, so the generated API description is unchanged.
async def add_piece_file(piece_id: uuid.UUID, request: Request, session: DbSession, actor: CurrentActor, file: UploadFile = File(...)) -> PieceFiles:
    """Attach one PNG, JPEG, WebP or PDF (5 MB, 10 per piece). Its real type is read from its first bytes; its name and the browser's type are not trusted."""
    piece = await _new_flow_piece(session, actor, piece_id)
    service.need(_may_change(actor, piece), "Only its author or an admin can attach files, and not once it is posted.")
    raw = await file.read(piece_files.MAX_BYTES + 1)  # second guard, bounded: never more than one byte over the limit is held
    await piece_files.add(session, piece, raw, file.filename, actor.user_id)
    service.log(session, piece, actor, "edited", "Attached a file.")
    await session.commit()
    return await _read(session, actor, piece)


router.add_api_route("/{piece_id}/files", add_piece_file, methods=["POST"], response_model=PieceFiles, status_code=201, route_class_override=_SizeGuardedRoute)


@router.get("/{piece_id}/files/{file_id}")
async def download_piece_file(piece_id: uuid.UUID, file_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """The file itself. The type sent is the one read from its bytes, with nosniff, so a browser never guesses another."""
    await _new_flow_piece(session, actor, piece_id)
    row = await piece_files.get(session, piece_id, file_id)
    return Response(content=row.data, media_type=row.content_type, headers={"Content-Disposition": piece_files.disposition(row), "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/{piece_id}/files/{file_id}", response_model=PieceFiles)
async def remove_piece_file(piece_id: uuid.UUID, file_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PieceFiles:
    piece = await _new_flow_piece(session, actor, piece_id)
    service.need(_may_change(actor, piece), "Only its author or an admin can remove files, and not once it is posted.")
    await piece_files.remove(session, piece, await piece_files.get(session, piece_id, file_id))
    service.log(session, piece, actor, "edited", "Removed a file.")
    await session.commit()
    return await _read(session, actor, piece)


@router.put("/{piece_id}/cover-file", response_model=PieceFiles)
async def set_piece_cover(piece_id: uuid.UUID, body: CoverChange, session: DbSession, actor: CurrentActor) -> PieceFiles:
    """Choose the cover image among the piece's own images, or clear it."""
    piece = await _new_flow_piece(session, actor, piece_id)
    service.need(_may_change(actor, piece), "Only its author or an admin can choose the cover, and not once it is posted.")
    await piece_files.set_cover(session, piece, body.file_id)
    service.log(session, piece, actor, "edited", "Chose the cover image." if body.file_id else "Cleared the cover image.")
    await session.commit()
    return await _read(session, actor, piece)
