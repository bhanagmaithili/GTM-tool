"""Settings → My outreach inboxes. The callback is where Google sends someone back, so it has no sign-in of its own: the one-time state is what vouches for it."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from gtm.integrations.gmail import Gmail, gmail_client
from gtm.modules.outreach import aliases, inboxes, one_off
from gtm.modules.outreach.alias_schemas import AliasAdd, AliasOptions
from gtm.modules.outreach.inboxes import CONNECT_COOKIE, STATE_TTL
from gtm.modules.outreach.schemas import ConnectLink, InboxChange, InboxesOverview, InboxSignature, TestMailSent
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach/inboxes", tags=["outreach"])


def gmail_dependency() -> Gmail:
    return gmail_client()


GoogleMail = Annotated[Gmail, Depends(gmail_dependency)]


@router.get("", response_model=InboxesOverview)
async def get_outreach_inboxes(session: DbSession, actor: CurrentActor) -> InboxesOverview:
    """Yours, or for an admin, everyone's."""
    return await inboxes.overview(session, actor, utc_now_naive())


@router.post("/connect", response_model=ConnectLink)
async def connect_outreach_inbox(response: Response, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> ConnectLink:
    url, nonce = await inboxes.start_connect(session, actor, gmail, utc_now_naive())
    if nonce:
        response.set_cookie(CONNECT_COOKIE, nonce, max_age=int(STATE_TTL.total_seconds()), httponly=True, samesite="lax", secure=inboxes.cookie_secure(), path=inboxes.callback_path())
    return ConnectLink(url=url)


@router.get("/one-off", response_model=one_off.OneOffOptions)
async def get_one_off_from(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> one_off.OneOffOptions:
    """The outreach inboxes and aliases of yours an email written on this person's page can go from, besides your own mailbox."""
    return await one_off.options(session, actor, contact_id, utc_now_naive())


@router.post("/one-off", response_model=one_off.OneOffSent)
async def send_one_off(body: one_off.OneOffSend, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> one_off.OneOffSent:
    """Send one email to one person now from an outreach inbox or alias of yours. It counts against that inbox's day."""
    return await one_off.send(session, actor, gmail, body, utc_now_naive())


@router.get("/callback", include_in_schema=False)
async def outreach_inbox_callback(request: Request, session: DbSession, gmail: GoogleMail, code: str | None = Query(None), state: str | None = Query(None), error: str | None = Query(None)) -> RedirectResponse:
    target = await inboxes.finish_connect(session, gmail, code, state, request.cookies.get(CONNECT_COOKIE), error, utc_now_naive())
    return RedirectResponse(target, status_code=302)


@router.get("/aliases", response_model=AliasOptions)
async def get_outreach_aliases(session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> AliasOptions:
    """The send-as aliases of your main mailbox, and which can be an outreach identity (spec 49.3)."""
    return await aliases.options(session, actor, gmail, utc_now_naive())


@router.post("/aliases", response_model=InboxesOverview)
async def add_outreach_alias(body: AliasAdd, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> InboxesOverview:
    return await aliases.add(session, actor, gmail, body.address, utc_now_naive())


@router.patch("/{inbox_id}", response_model=InboxesOverview)
async def change_outreach_inbox(inbox_id: uuid.UUID, body: InboxChange, session: DbSession, actor: CurrentActor) -> InboxesOverview:
    return await inboxes.change(session, actor, inbox_id, body, utc_now_naive())


@router.post("/{inbox_id}/waive-warmup", response_model=InboxesOverview)
async def waive_outreach_inbox_warmup(inbox_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> InboxesOverview:
    return await inboxes.waive_warmup(session, actor, inbox_id, utc_now_naive())


@router.post("/{inbox_id}/resume", response_model=InboxesOverview)
async def resume_outreach_inbox(inbox_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> InboxesOverview:
    return await inboxes.resume(session, actor, inbox_id, utc_now_naive())


@router.put("/{inbox_id}/signature", response_model=InboxesOverview)
async def change_outreach_inbox_signature(inbox_id: uuid.UUID, body: InboxSignature, session: DbSession, actor: CurrentActor) -> InboxesOverview:
    return await inboxes.change_signature(session, actor, inbox_id, body, utc_now_naive())


@router.post("/{inbox_id}/test-mail", response_model=TestMailSent)
async def send_outreach_inbox_test_mail(inbox_id: uuid.UUID, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> TestMailSent:
    return await inboxes.send_test(session, actor, gmail, inbox_id, utc_now_naive())


@router.post("/{inbox_id}/refresh-signature", response_model=InboxesOverview)
async def refresh_outreach_inbox_signature(inbox_id: uuid.UUID, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> InboxesOverview:
    return await inboxes.refresh_signature(session, actor, gmail, inbox_id, utc_now_naive())


@router.post("/{inbox_id}/disconnect", response_model=InboxesOverview)
async def disconnect_outreach_inbox(inbox_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> InboxesOverview:
    return await inboxes.disconnect(session, actor, inbox_id, utc_now_naive())
