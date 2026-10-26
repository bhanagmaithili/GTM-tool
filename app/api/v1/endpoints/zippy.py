"""Zippy chat endpoints — conversations, messages, one-turn sends."""
from __future__ import annotations

import logging
from datetime import datetime
from html import escape
from typing import Any, Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import select as sm_select

from app.config import settings
from app.core.dependencies import CurrentUser, DBSession
from app.models.zippy import (
    ZippyConversation,
    ZippyMessage,
)
from app.services import zippy_actions
from app.services.zippy_agent import AgentTurn, run_turn
from app.services.zippy_docs.storage import load_document, retention_days

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/zippy", tags=["zippy"])


# ── Schemas ───────────────────────────────────────────────────────────────────


class ZippyMessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    citations: Optional[list[dict]] = None
    artifacts: Optional[list[dict]] = None
    created_at: str


class ZippyConversationSummary(BaseModel):
    id: UUID
    title: str
    summary: Optional[str] = None
    updated_at: str
    created_at: str
    message_count: int
    is_pinned: bool = False


class ZippyConversationDetail(BaseModel):
    id: UUID
    title: str
    summary: Optional[str] = None
    messages: list[ZippyMessageResponse]
    created_at: str
    updated_at: str
    is_pinned: bool = False


class SendMessageRequest(BaseModel):
    conversation_id: Optional[UUID] = None
    message: str
    source_ids: Optional[list[str]] = None  # Restrict retrieval to these files.
    # Optional image payload for vision-enabled turns (e.g. a LinkedIn
    # profile screenshot the user wants Zippy to read). We don't persist
    # the image — it only travels into the current Claude call.
    image_base64: Optional[str] = None
    image_media_type: Optional[str] = None
    # The browser's IANA time zone (e.g. "Asia/Kolkata"), so "tomorrow" means
    # the user's tomorrow. Falls back to the workspace time zone.
    timezone: Optional[str] = None


# The model API rejects images over 5 MB; the composer caps attachments below
# that, and anything larger that still arrives gets a clear 413 here instead
# of a generic "Zippy failed" from the model call.
MAX_IMAGE_BASE64_CHARS = 5 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


class SendMessageResponse(BaseModel):
    conversation_id: UUID
    message: ZippyMessageResponse


# ── Helpers ───────────────────────────────────────────────────────────────────


def _message_to_response(msg: ZippyMessage) -> ZippyMessageResponse:
    return ZippyMessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        citations=msg.citations,
        artifacts=msg.artifacts,
        created_at=msg.created_at.isoformat() if msg.created_at else "",
    )


def _agent_turn_to_response(turn: AgentTurn) -> SendMessageResponse:
    return SendMessageResponse(
        conversation_id=turn.conversation_id,
        message=ZippyMessageResponse(
            id=turn.message_id,
            conversation_id=turn.conversation_id,
            role="assistant",
            content=turn.content,
            citations=turn.citations or None,
            artifacts=turn.artifacts or None,
            created_at=turn.created_at.isoformat(),
        ),
    )


# ── Generated-document download ───────────────────────────────────────────────
#
# Zippy's generators used to write .docx/.xlsx/.pptx files to a directory inside
# the container and publish them through a StaticFiles mount at /zippy_outputs.
# With two backend replicas and no shared volume that link was a coin flip — the
# file only existed on the pod that generated it — and every restart or redeploy
# destroyed the lot. The bytes now live in Postgres (see
# app.services.zippy_docs.storage) and are served from here, which every replica
# can do and which survives a restart.
#
# This route is intentionally NOT behind CurrentUser. The link is rendered as a
# plain <a href target="_blank"> in the chat transcript, and browser navigation
# cannot carry the app's bearer token, so requiring auth would turn every
# download into a 401. The 256-bit token in the path is the credential instead —
# the same capability-URL posture as the static mount it replaces, but with far
# more entropy than the old guessable "mom-Acme-2026-08-17-a1b2c3.docx" names.


def _wants_json(request: Request) -> bool:
    """True when the caller is an API client rather than a navigating browser."""
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept:
        return False
    return "application/json" in accept or accept in ("", "*/*")


def document_unavailable_response(
    request: Request,
    *,
    status_code: int,
    headline: str,
    detail: str,
) -> Response:
    """Explain why a document link is dead, instead of a bare 404.

    A missing file used to produce an unstyled framework 404 with no indication
    of what had happened or what to do about it, which is indistinguishable from
    the app being broken. Since these links are opened by clicking an anchor,
    the browser renders whatever comes back — so return a real page that names
    the cause and points at the fix (ask Zippy to regenerate it), and reserve
    the JSON shape for programmatic callers.
    """
    if _wants_json(request):
        return JSONResponse(
            status_code=status_code,
            content={"detail": detail, "error": headline},
        )

    # Escaped even though every value here is server-side: `detail` embeds the
    # stored filename, which comes from a generator's slug of a user-supplied
    # client name. The slug strips angle brackets today — this makes the page
    # safe regardless of whether it always will.
    headline = escape(headline)
    detail = escape(detail)
    app_url = escape((settings.FRONTEND_URL or "").rstrip("/"), quote=True)
    back_link = (
        f'<p class="actions"><a href="{app_url}/zippy">Back to Zippy</a></p>'
        if app_url
        else ""
    )
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{headline}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{
    margin: 0; min-height: 100vh; display: flex; align-items: center;
    justify-content: center; background: #faf9f7; color: #1c1917;
    font: 15px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }}
  .card {{
    max-width: 30rem; margin: 2rem; padding: 2rem 2.25rem; background: #fff;
    border: 1px solid #e7e5e4; border-radius: 14px;
    box-shadow: 0 1px 3px rgba(0,0,0,.06);
  }}
  h1 {{ margin: 0 0 .75rem; font-size: 1.15rem; letter-spacing: -.01em; }}
  p {{ margin: 0 0 .75rem; color: #57534e; }}
  .actions a {{
    display: inline-block; margin-top: .5rem; padding: .5rem .9rem;
    background: #7c3aed; color: #fff; border-radius: 8px;
    text-decoration: none; font-weight: 600;
  }}
  @media (prefers-color-scheme: dark) {{
    body {{ background: #1c1917; color: #f5f5f4; }}
    .card {{ background: #292524; border-color: #44403c; }}
    p {{ color: #d6d3d1; }}
  }}
</style>
</head>
<body>
  <div class="card">
    <h1>{headline}</h1>
    <p>{detail}</p>
    <p>Ask Zippy to generate it again — the conversation it came from still has
       all the context.</p>
    {back_link}
  </div>
</body>
</html>"""
    return HTMLResponse(content=html, status_code=status_code)


@router.get("/documents/{token}")
async def download_document(token: str, request: Request) -> Response:
    """Serve a Zippy-generated document by capability token."""
    record = await load_document(token)

    if record is None:
        return document_unavailable_response(
            request,
            status_code=404,
            headline="This document isn’t available",
            detail=(
                "We couldn’t find a document for this link. It may have been "
                "removed, or the link may be incomplete."
            ),
        )

    if record.expires_at and record.expires_at < datetime.utcnow():
        return document_unavailable_response(
            request,
            status_code=410,
            headline="This document has expired",
            detail=(
                f"Zippy keeps generated documents for {retention_days()} days. "
                f"“{record.filename}” was created on "
                f"{record.created_at.strftime('%d %b %Y')} and has since been "
                "cleared."
            ),
        )

    # ASCII-only fallback plus RFC 5987 form, so a client name with an accent
    # cannot produce a header the browser rejects.
    ascii_name = (
        record.filename.encode("ascii", "replace").decode("ascii").replace('"', "")
    )
    quoted = quote(record.filename)
    return Response(
        content=record.data,
        media_type=record.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quoted}"
            ),
            "Content-Length": str(len(record.data)),
            # Immutable content behind an unguessable token — but keep it
            # private so no shared cache holds a document the token owner
            # later expects to have expired.
            "Cache-Control": "private, max-age=3600",
        },
    )


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("/send", response_model=SendMessageResponse)
async def send_message(
    payload: SendMessageRequest,
    session: DBSession,
    current_user: CurrentUser,
) -> SendMessageResponse:
    """Send a user message, run the agent, return the assistant reply."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="message cannot be empty")
    if payload.image_base64:
        if len(payload.image_base64) > MAX_IMAGE_BASE64_CHARS:
            raise HTTPException(status_code=413, detail="Image is too large — attach one under 3.5 MB.")
        if (payload.image_media_type or "").lower() not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(status_code=415, detail="Attach a PNG, JPEG, GIF or WebP image.")

    try:
        turn = await run_turn(
            session,
            user_id=current_user.id,
            user_message=payload.message,
            conversation_id=payload.conversation_id,
            source_ids=payload.source_ids,
            image_base64=payload.image_base64,
            image_media_type=payload.image_media_type,
            timezone_name=payload.timezone,
        )
    except RuntimeError:
        # Config errors (missing API key etc.) — surface as 503 so the UI can
        # show a "Zippy is not configured" state. The real detail goes to logs;
        # we never echo internal config text back to the client.
        logger.exception("Zippy turn failed: not configured")
        raise HTTPException(status_code=503, detail="Zippy is not configured")
    except Exception:
        logger.exception("Zippy turn failed")
        raise HTTPException(status_code=500, detail="Zippy failed")

    return _agent_turn_to_response(turn)


@router.get("/conversations", response_model=list[ZippyConversationSummary])
async def list_conversations(
    session: DBSession,
    current_user: CurrentUser,
    limit: int = 30,
) -> list[ZippyConversationSummary]:
    stmt = (
        sm_select(ZippyConversation)
        .where(
            ZippyConversation.user_id == current_user.id,
            ZippyConversation.is_archived.is_(False),
        )
        .order_by(
            ZippyConversation.is_pinned.desc(),
            ZippyConversation.updated_at.desc(),
        )
        .limit(limit)
    )
    result = await session.execute(stmt)
    conversations = list(result.scalars().all())

    # Count messages per conversation in a single grouped query for the
    # sidebar — the old per-conversation loop loaded every message row
    # (content + tool_trace JSONB) just to take len() of it.
    counts: dict = {}
    if conversations:
        count_rows = await session.execute(
            sm_select(ZippyMessage.conversation_id, func.count())
            .where(ZippyMessage.conversation_id.in_([c.id for c in conversations]))
            .group_by(ZippyMessage.conversation_id)
        )
        counts = {row[0]: row[1] for row in count_rows.all()}

    summaries: list[ZippyConversationSummary] = []
    for convo in conversations:
        count = counts.get(convo.id, 0)
        summaries.append(
            ZippyConversationSummary(
                id=convo.id,
                title=convo.title,
                summary=convo.summary,
                message_count=count,
                is_pinned=bool(convo.is_pinned),
                created_at=convo.created_at.isoformat() if convo.created_at else "",
                updated_at=convo.updated_at.isoformat() if convo.updated_at else "",
            )
        )
    return summaries


@router.get("/conversations/{conversation_id}", response_model=ZippyConversationDetail)
async def get_conversation(
    conversation_id: UUID,
    session: DBSession,
    current_user: CurrentUser,
) -> ZippyConversationDetail:
    stmt = sm_select(ZippyConversation).where(
        ZippyConversation.id == conversation_id,
        ZippyConversation.user_id == current_user.id,
    )
    result = await session.execute(stmt)
    convo = result.scalar_one_or_none()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    messages_stmt = (
        sm_select(ZippyMessage)
        .where(ZippyMessage.conversation_id == conversation_id)
        .order_by(ZippyMessage.created_at.asc())
    )
    messages_result = await session.execute(messages_stmt)
    messages = list(messages_result.scalars().all())

    return ZippyConversationDetail(
        id=convo.id,
        title=convo.title,
        summary=convo.summary,
        is_pinned=bool(convo.is_pinned),
        messages=[_message_to_response(m) for m in messages],
        created_at=convo.created_at.isoformat() if convo.created_at else "",
        updated_at=convo.updated_at.isoformat() if convo.updated_at else "",
    )


class ArchiveRequest(BaseModel):
    is_archived: bool = True


@router.post("/conversations/{conversation_id}/archive")
async def archive_conversation(
    conversation_id: UUID,
    payload: ArchiveRequest,
    session: DBSession,
    current_user: CurrentUser,
) -> dict[str, Any]:
    stmt = sm_select(ZippyConversation).where(
        ZippyConversation.id == conversation_id,
        ZippyConversation.user_id == current_user.id,
    )
    result = await session.execute(stmt)
    convo = result.scalar_one_or_none()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")
    convo.is_archived = payload.is_archived
    session.add(convo)
    await session.commit()
    return {"id": str(convo.id), "is_archived": convo.is_archived}


class UpdateConversationRequest(BaseModel):
    title: Optional[str] = None
    is_pinned: Optional[bool] = None


@router.patch("/conversations/{conversation_id}", response_model=ZippyConversationSummary)
async def update_conversation(
    conversation_id: UUID,
    payload: UpdateConversationRequest,
    session: DBSession,
    current_user: CurrentUser,
) -> ZippyConversationSummary:
    """Rename and/or pin a conversation. Any omitted field is left as-is."""
    stmt = sm_select(ZippyConversation).where(
        ZippyConversation.id == conversation_id,
        ZippyConversation.user_id == current_user.id,
    )
    result = await session.execute(stmt)
    convo = result.scalar_one_or_none()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if payload.title is not None:
        cleaned = payload.title.strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="title cannot be empty")
        if len(cleaned) > 200:
            raise HTTPException(status_code=400, detail="title too long (max 200 chars)")
        convo.title = cleaned
    if payload.is_pinned is not None:
        convo.is_pinned = bool(payload.is_pinned)

    session.add(convo)
    await session.commit()
    await session.refresh(convo)

    count_stmt = sm_select(ZippyMessage).where(ZippyMessage.conversation_id == convo.id)
    count_result = await session.execute(count_stmt)
    count = len(list(count_result.scalars().all()))

    return ZippyConversationSummary(
        id=convo.id,
        title=convo.title,
        summary=convo.summary,
        message_count=count,
        is_pinned=bool(convo.is_pinned),
        created_at=convo.created_at.isoformat() if convo.created_at else "",
        updated_at=convo.updated_at.isoformat() if convo.updated_at else "",
    )


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: UUID,
    session: DBSession,
    current_user: CurrentUser,
) -> Response:
    """Hard-delete a conversation and all of its messages.

    We chose a true delete (not just `is_archived=True`) because users
    pressing the trash icon expect the row to disappear and not linger as
    hidden state. Messages are removed in the same transaction so we
    never leave orphans.
    """
    stmt = sm_select(ZippyConversation).where(
        ZippyConversation.id == conversation_id,
        ZippyConversation.user_id == current_user.id,
    )
    result = await session.execute(stmt)
    convo = result.scalar_one_or_none()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    msgs_stmt = sm_select(ZippyMessage).where(ZippyMessage.conversation_id == convo.id)
    msgs_result = await session.execute(msgs_stmt)
    for msg in msgs_result.scalars().all():
        await session.delete(msg)
    await session.delete(convo)
    await session.commit()
    return Response(status_code=204)


# ── Pending actions (Confirm / Cancel on a Zippy proposal card) ─────────────


class PendingActionResponse(BaseModel):
    message_id: UUID
    action: dict


async def _load_message_for_update(session, message_id: UUID, user_id: UUID) -> ZippyMessage:
    """The caller's own message, row-locked so two clicks can't both claim it."""
    stmt = (
        sm_select(ZippyMessage)
        .join(ZippyConversation, ZippyConversation.id == ZippyMessage.conversation_id)
        .where(ZippyMessage.id == message_id, ZippyConversation.user_id == user_id)
        .with_for_update(of=ZippyMessage)
        .execution_options(populate_existing=True)
    )
    message = (await session.execute(stmt)).scalar_one_or_none()
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return message


async def _save_action(session, message: ZippyMessage, action_id: str, **updates) -> dict:
    message.artifacts = zippy_actions.with_action(list(message.artifacts or []), action_id, **updates)
    flag_modified(message, "artifacts")
    session.add(message)
    await session.commit()
    return zippy_actions.find_action(message.artifacts, action_id) or {}


@router.post(
    "/messages/{message_id}/actions/{action_id}/confirm",
    response_model=PendingActionResponse,
)
async def confirm_action(
    message_id: UUID,
    action_id: str,
    session: DBSession,
    current_user: CurrentUser,
    background_tasks: BackgroundTasks,
) -> PendingActionResponse:
    """Apply a change Zippy proposed — the only way a Zippy write happens."""
    message = await _load_message_for_update(session, message_id, current_user.id)
    action = zippy_actions.find_action(message.artifacts, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    now = datetime.utcnow()
    if not zippy_actions.can_claim(action, now):
        status = action.get("status")
        detail = {
            zippy_actions.STATUS_APPLIED: "This change was already applied.",
            zippy_actions.STATUS_CANCELLED: "This change was cancelled.",
            zippy_actions.STATUS_APPLYING: "This change is being applied.",
        }.get(status, f"This change can't be applied (status: {status}).")
        raise HTTPException(status_code=409, detail=detail)

    # Claim before applying: the apply path commits, which ends the row lock,
    # so the claim is what stops a double click from applying twice.
    action = await _save_action(
        session, message, action_id, status=zippy_actions.STATUS_APPLYING, claimed_at=now.isoformat()
    )
    try:
        result = await zippy_actions.apply_action(session, user=current_user, action=action)
    except zippy_actions.ActionError as exc:
        await session.rollback()
        message = await _load_message_for_update(session, message_id, current_user.id)
        await _save_action(session, message, action_id, status=zippy_actions.STATUS_FAILED, error=str(exc))
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:
        logger.exception("Zippy action %s failed", action_id)
        await session.rollback()
        message = await _load_message_for_update(session, message_id, current_user.id)
        await _save_action(
            session, message, action_id, status=zippy_actions.STATUS_FAILED, error="Something went wrong applying this change."
        )
        raise HTTPException(status_code=500, detail="Something went wrong applying this change.")

    message = await _load_message_for_update(session, message_id, current_user.id)
    action = await _save_action(
        session,
        message,
        action_id,
        status=zippy_actions.STATUS_APPLIED,
        applied_at=datetime.utcnow().isoformat(),
        applied_by=str(current_user.id),
        result=result,
    )

    if result.get("stage_changed"):
        # Same live alert a manual stage move sends (PATCH /deals/{id}/stage).
        # The change is already applied; a problem here must not turn the
        # response into an error.
        try:
            from app.api.v1.endpoints.deals import _send_stage_change_alert_background

            background_tasks.add_task(
                _send_stage_change_alert_background,
                result.get("deal_name") or "",
                result.get("from_stage") or "",
                result.get("to_stage") or "",
                current_user.name or current_user.email,
                now,
            )
        except Exception:
            logger.exception("Could not schedule the stage-change alert for Zippy action %s", action_id)
    return PendingActionResponse(message_id=message_id, action=action)


@router.post(
    "/messages/{message_id}/actions/{action_id}/cancel",
    response_model=PendingActionResponse,
)
async def cancel_action(
    message_id: UUID,
    action_id: str,
    session: DBSession,
    current_user: CurrentUser,
) -> PendingActionResponse:
    """Dismiss a proposal without applying it."""
    message = await _load_message_for_update(session, message_id, current_user.id)
    action = zippy_actions.find_action(message.artifacts, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    if action.get("status") != zippy_actions.STATUS_PENDING:
        raise HTTPException(status_code=409, detail=f"This change is already {action.get('status')}.")
    action = await _save_action(session, message, action_id, status=zippy_actions.STATUS_CANCELLED)
    return PendingActionResponse(message_id=message_id, action=action)


@router.get("/companies", response_model=list[str])
async def list_company_names(
    session: DBSession,
    current_user: CurrentUser,
) -> list[str]:
    """Return the caller's visible company names for fuzzy matching in the Zippy composer.

    Account-scoped like every other company-browse surface: this fed the
    composer the FULL account list to any authenticated user, which leaked the
    names of accounts the caller cannot otherwise see.
    """
    from app.models.company import Company
    from app.repositories.company import company_visibility_filter

    result = await session.execute(
        sm_select(Company.name)
        .where(company_visibility_filter(current_user.id, current_user.is_admin))
        .order_by(Company.name)
    )
    names = [row[0] for row in result.all() if row[0]]
    return names
