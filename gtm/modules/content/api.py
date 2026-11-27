"""Marketing's Review and send: content pieces (a post, a newsletter, a page, ad copy) drafted, reviewed, sent back or approved. Nothing is posted from here."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.content import account_pages, bell, brief_check, chains, comments, competitor, links, piece_extras, piece_fields, piece_files_api, pieces_view, posting, publish_api, recheck_api, research_notes, service, tool_publish_api, tool_publish_flow
from gtm.modules.content_sequences import agent as content_agent
from gtm.modules.content_sequences import measure_api
from gtm.modules.content.models import ContentPieceRecord as Record
from gtm.modules.content.comment_schemas import CommentIn
from gtm.modules.content.schemas import ApproveIn, ContentPiece, ContentPieceChange, ContentPieceCounts, ContentPieceCreate, ContentPieceDetail, Say, Scope, Status
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

from gtm.modules.content.brief_check import BriefCheck  # noqa: E402

router = APIRouter(prefix="/content-pieces", tags=["content"])
router.include_router(account_pages.router)  # lane 2 row 28: /account-pages, before /{piece_id}
router.include_router(piece_files_api.router)  # slice E3: /files/usage before /{piece_id}, and /{piece_id}/files
router.include_router(posting.router)  # R2: first, so /settings is not read as a piece id
router.include_router(publish_api.router)  # publish step P1: /publish-targets before /{piece_id}
router.include_router(tool_publish_api.router)  # X-2: /publish-slots, /tool-publish-refresh and /{piece_id}/tool-publish
router.include_router(measure_api.router)  # S3: /{piece_id}/measure
router.include_router(recheck_api.router)  # /{piece_id}/recheck: the Checker reads an edited draft again


@router.get("", response_model=list[ContentPiece])
async def list_content_pieces(
    session: DbSession, actor: CurrentActor, scope: Annotated[Scope, Query()] = "mine", status: Status | None = None,
    view: Annotated[pieces_view.View | None, Query(description="The Pieces page's tab: review (waiting on you), pending (in review with someone else), ready (approved, not posted), published (posted) or all. New-flow channels' pieces only; when given, `scope` is ignored.")] = None,
) -> list[ContentPiece]:
    """Pieces for the Marketing team: waiting on you (mine), waiting for your approval, ones you drafted, or all."""
    service.require_marketing(actor)
    if view:
        return await service.items(session, actor, await pieces_view.rows(session, actor.user_id, view, status))
    return await service.items(session, actor, await service.listing(session, actor, scope, status))


@router.get("/counts", response_model=ContentPieceCounts)
async def get_content_piece_counts(session: DbSession, actor: CurrentActor) -> ContentPieceCounts:
    service.require_marketing(actor)
    n = await service.counts(session, actor)  # every tab's number from the same queues as its rows, for any person
    return ContentPieceCounts(waiting_on_me=n["waiting_on_me"], approving=n["to_approve"], ready_to_make_live=n["ready_to_make_live"], my_drafts=n["my_drafts"], all=n["all"], **await pieces_view.counts(session, actor.user_id))


@router.post("", response_model=ContentPieceDetail, status_code=201)
async def create_content_piece(body: ContentPieceCreate, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """A manual draft: you are its author and it is waiting on you until you send it for review."""
    service.require_marketing(actor)
    await links.check_links(session, body.account_id, body.fact_ids)
    await links.check_claims(session, body.claim_ids)
    approver_id = body.approver_id or await posting.standing_approver(session, body.kind)
    await service.check_approver(session, approver_id)
    await piece_fields.need_new_flow_for(session, service.tidy(body.channel), body.model_dump(include={"cta_text", "cta_route", "editor"}))
    now = utc_now_naive()
    piece = Record(id=uuid.uuid4(), kind=body.kind, title=service.need_title(body.title), body=body.body, link=service.tidy(body.link), channel=service.tidy(body.channel),
                   program=service.tidy(body.program), status="draft", author_id=actor.user_id, owner_id=actor.user_id, approver_id=approver_id,
                   account_id=body.account_id, byline_id=await service.check_byline(session, body.byline_id), fact_ids=[str(i) for i in body.fact_ids], claim_ids=[str(i) for i in body.claim_ids], cta_text=service.tidy(body.cta_text), cta_route=service.tidy(body.cta_route), editor=body.editor, created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(piece)
    await session.flush()
    await competitor.set_value(session, piece, body.competitor, now)
    service.log(session, piece, actor, "created")
    await session.commit()
    return await service.detail(session, actor, piece)


@router.get("/{piece_id}", response_model=ContentPieceDetail)
async def get_content_piece(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    service.require_marketing(actor)
    return await service.detail(session, actor, await service.get(session, piece_id))


@router.get("/{piece_id}/brief-check", response_model=BriefCheck)
async def brief_check_of_piece(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BriefCheck:
    """Did the draft meet its slot's brief (length, keywords by the Keyword Inclusion Guide, call to action)? Warn only; reads the piece, writes nothing."""
    service.require_marketing(actor)
    return await brief_check.check(session, await service.get(session, piece_id))


@router.patch("/{piece_id}", response_model=ContentPieceDetail)
async def change_content_piece(piece_id: uuid.UUID, body: ContentPieceChange, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Edit the draft: its author or an admin, while it is a draft or sent back (send it back first to change what is in review)."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_edit(actor, piece, (await service.step_people(session, piece))[0]), "Only its author or an admin can change it.")
    if not await comments.author_may_edit(session, actor, piece):  # in review and waiting on the author's answer to a comment: the author may edit
        service.need_status(piece, *service.EDITABLE)
    sent = body.model_dump(exclude_unset=True)
    await piece_fields.need_new_flow_for(session, service.tidy(sent["channel"]) if "channel" in sent else piece.channel, sent)  # call to action / editor only on a new-flow channel
    if "approver_id" in sent:
        await service.check_approver(session, sent["approver_id"])
        piece.approver_id = sent["approver_id"]
    if "account_id" in sent or "fact_ids" in sent:
        account_id = sent["account_id"] if "account_id" in sent else piece.account_id
        fact_ids = sent["fact_ids"] if sent.get("fact_ids") is not None else ([] if "account_id" in sent and account_id != piece.account_id else [uuid.UUID(str(i)) for i in piece.fact_ids or []])
        await links.check_links(session, account_id, fact_ids)
        piece.account_id, piece.fact_ids = account_id, [str(i) for i in fact_ids]
    if "byline_id" in sent:
        piece.byline_id = await service.check_byline(session, sent["byline_id"])
    if sent.get("claim_ids") is not None:
        await links.check_claims(session, sent["claim_ids"])
        piece.claim_ids = [str(i) for i in sent["claim_ids"]]
    if "title" in sent:
        piece.title = service.need_title(sent["title"] or "")
    if sent.get("kind") not in (None, piece.kind) and piece.stage > 1:
        raise Conflict("Its kind can't change once it has passed its first approval stage.")
    for name in ("kind", "body"):
        if sent.get(name) is not None:
            setattr(piece, name, sent[name])
    for name in ("channel", "program", "link", "cta_text", "cta_route", "editor"):
        if name in sent:
            setattr(piece, name, service.tidy(sent[name]))
    if "competitor" in sent:
        await competitor.set_value(session, piece, sent["competitor"], utc_now_naive())
    if "research_notes" in sent:
        await research_notes.set_value(session, piece, sent["research_notes"], utc_now_naive())
    if sent.get("use_search_evidence") is not None:
        await research_notes.set_evidence(session, piece, bool(sent["use_search_evidence"]), utc_now_naive())
    service.log(session, piece, actor, "edited")
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/comment", response_model=ContentPieceDetail)
async def comment_on_content_piece(piece_id: uuid.UUID, body: CommentIn, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """A comment, optionally on a quoted selection of the draft. The piece's author is told on the bell."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    await comments.add(session, piece, actor, body)
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/comments/{comment_id}/resolve", response_model=ContentPieceDetail)
async def resolve_content_piece_comment(piece_id: uuid.UUID, comment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Mark one comment resolved (it stays in the history, with a line saying who resolved it)."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    await comments.resolve(session, piece, actor, comment_id)
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/submit", response_model=ContentPieceDetail)
async def submit_content_piece(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Send it for review: it now waits on its approver."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_edit(actor, piece, (await service.step_people(session, piece))[0]), "Only its author or an admin can send it for review.")
    if await comments.author_may_edit(session, actor, piece):  # waiting on the author's answer to a comment: sending again hands it back to the reviewer (open comments never block it)
        await comments.resend(session, actor, piece)
        await session.commit()
        return await service.detail(session, actor, piece)
    service.need_status(piece, *service.EDITABLE)
    if not (piece.body or "").strip():
        raise Unprocessable("No draft yet. Write or wait for the draft before sending it for review.")
    if piece.check_at is None and piece.check_verdict is None and await piece_extras.checker_applies(session, piece):
        raise Unprocessable("The Checker hasn't read this draft yet. Send it for review once it has.")
    await competitor.need_before_review(session, piece)
    await piece_fields.need_required(session, piece)  # new-flow channels only: says in words what is still empty
    await chains.start(session, actor, piece)
    service.need_approver(piece)
    piece.status, piece.owner_id = "in_review", piece.approver_id
    service.log(session, piece, actor, "submitted")
    await bell.notify_to_review(session, piece)
    await content_agent.recheck_before_review(session, piece, utc_now_naive())  # once, only if edited since the last check; display only, never blocks the send
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/send-back", response_model=ContentPieceDetail)
async def send_back_content_piece(piece_id: uuid.UUID, body: Say, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """The approver sends it back to its author, with what to change."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_review(actor, piece, (await service.step_people(session, piece))[1]), "Only its approver or an admin can send it back.")
    service.need_status(piece, "in_review")
    service.need_someone_else(actor, piece)
    piece.status, piece.owner_id = "sent_back", piece.author_id
    service.log(session, piece, actor, "sent_back", body.body.strip())
    await bell.notify_sent_back(session, piece, bell.changes_in(body.body))
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/approve", response_model=ContentPieceDetail)
async def approve_content_piece(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor, body: ApproveIn | None = None) -> ContentPieceDetail:
    """The approver approves it; it goes back to its author, who posts it by hand. Nothing is posted from here. A draft whose Checker failed needs a reason (body.reason): it is kept with the approval."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_review(actor, piece, (await service.step_people(session, piece))[1]), "Only its approver or an admin can approve it.")
    service.need_status(piece, "in_review")
    service.need_someone_else(actor, piece)
    accepted = piece_extras.accepted_text(piece, body.reason if body else None)  # None unless the Checker failed; then the reason is required
    open_comments = await comments.open_count(session, piece.id)  # approving with open comments is allowed; the screen warns first
    if await chains.approve(session, actor, piece):
        piece.status, piece.owner_id, piece.approved_at, piece.approved_by_id = "approved", piece.author_id, utc_now_naive(), actor.user_id
        service.log(session, piece, actor, "approved", accepted)
        await content_agent.start_package(session, piece, utc_now_naive())
        await tool_publish_flow.on_approved(session, piece)  # X-2: nothing unless this kind's publish slot is on
    elif accepted:
        service.log(session, piece, actor, "comment", accepted)  # a middle step: the reason is kept as a line of its own
    if body and (body.note or "").strip():
        service.log(session, piece, actor, "comment", comments.encode(body.note.strip(), closed=True))  # the approver's word, kept with the piece (not an open comment)
    await bell.after_approve(session, piece)
    await session.commit()
    answer = await service.detail(session, actor, piece)
    answer.open_comments = open_comments
    return answer
