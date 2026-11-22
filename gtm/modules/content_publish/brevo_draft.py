"""Newsletter on the new Publish screen: "Create the Brevo draft" makes (or updates) ONE draft campaign in Brevo from the agent's Brevo package (subject, preheader, body, tracked link; sender and list as the packager echoed them from Marketing settings).

DRAFT ONLY. It goes through gtm/integrations/brevo_campaigns.py, which has no send, schedule or status change, and this module only ever calls create_draft, update_draft and campaign (read). A second press updates the SAME draft (Brevo's id is kept in
the piece's story as a ``brevo_draft`` line, so no column and no migration); it never makes a second one, and it refuses when Brevo no longer has the draft or it is no longer a draft there. The old-flow Brevo tool (tool_publish_brevo, content_tool_publishes) is not touched.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from html import escape
from typing import Any

from sqlalchemy import select

from gtm.integrations.brevo_campaigns import BrevoCampaigns
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import NotConnected, ToolSaysNo
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content_publish.schemas import BrevoDraft
from gtm.modules.content_sequences import pipeline
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Unprocessable

KIND = "brevo_draft"
LINE = re.compile(r"Brevo campaign (\d+) \((created|updated)\)")  # the story line reads 'Draft in Brevo, not sent. Brevo campaign 501 (created).' and is also where the id is kept
STATUS = "Draft in Brevo, not sent"
BREVO_APP = "https://app.brevo.com"
NO_PACKAGE = (
    "There is no Brevo package for this piece yet. It appears when the agent has packaged the approved newsletter."
)
GONE = "Brevo no longer has this draft, so nothing was changed. Check Brevo; the CRM does not make a second draft."
NOT_A_DRAFT = "That campaign is no longer a draft in Brevo ({status}), so nothing was changed. Edit it in Brevo."


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _url(campaign_id: int) -> str:
    return f"{BREVO_APP}/marketing-campaign/edit/{int(campaign_id)}"


async def package_of(session: DbSession, piece_id: uuid.UUID) -> dict[str, Any] | None:
    """The newest run's Brevo package for this piece, or None. A stub's note and a raw Studio envelope are not packages."""
    found = None
    for package in (
        await session.scalars(
            select(Run.package)
            .where(Run.piece_id == piece_id, Run.package.is_not(None))
            .order_by(Run.period_start, Run.created_at)
        )
    ).all():
        found = (
            package
            if isinstance(package, dict)
            and not package.get("stub")
            and not pipeline.is_envelope(package)
            and package.get("target") == "brevo"
            else None
        )
    return found


def _list_ids(package: dict[str, Any]) -> list[int]:
    ids = (package.get("recipients") or {}).get("listIds") if isinstance(package.get("recipients"), dict) else None
    return [i for i in ids or [] if isinstance(i, int) and not isinstance(i, bool)]


def problem_with(package: dict[str, Any] | None) -> str | None:
    """Why a draft cannot be made from this package yet, in plain words (None when it can). The package must be a Brevo DRAFT that is not to be sent."""
    if package is None:
        return NO_PACKAGE
    if package.get("send") is not False or package.get("mode") != "draft":
        return "The package is not a draft with send false, so it is not used. The CRM never sends a newsletter."
    sender = package.get("sender") if isinstance(package.get("sender"), dict) else {}
    lacking = [
        name
        for name, have in (
            ("a subject", _text(package.get("subject"))),
            ("the sender's name and address", _text(sender.get("name")) and _text(sender.get("email"))),
            ("the newsletter's text", _text(package.get("htmlContent"))),
        )
        if not have
    ]
    if lacking:
        return "The Brevo package is missing " + ", ".join(lacking) + "."
    if not _list_ids(package):
        return "Set the Brevo list for this newsletter first (Marketing settings, content_brevo_list_ids); a draft needs a list."
    return None


def html_of(package: dict[str, Any]) -> str:
    """The body from the package, with the tracked link added once at the end when the body does not already carry it."""
    html = _text(package.get("htmlContent"))
    link = _text(
        (package.get("link") or {}).get("url") if isinstance(package.get("link"), dict) else package.get("link")
    )
    return (
        html if not link or link in html else f'{html}\n<p><a href="{escape(link, quote=True)}">{escape(link)}</a></p>'
    )


async def drafts_of(session: DbSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Per piece, the newest ``brevo_draft`` line of its story: {campaign_id, made_at, updated_at}."""
    out: dict[uuid.UUID, dict[str, Any]] = {}
    if not ids:
        return out
    for piece_id, body, at in (
        await session.execute(
            select(Event.piece_id, Event.body, Event.created_at)
            .where(Event.piece_id.in_(ids), Event.kind == KIND)
            .order_by(Event.created_at, Event.id)
        )
    ).all():
        found = LINE.search(body or "")
        if found is None:
            continue
        campaign_id, did = int(found.group(1)), found.group(2)
        said = {"did": did}
        first = out.get(piece_id, {}).get("made_at") or (at if said.get("did") == "created" else None)
        out[piece_id] = {"campaign_id": campaign_id, "made_at": first or at, "updated_at": at}
    return out


def view_of(piece: Piece, package: dict[str, Any] | None, draft: dict[str, Any] | None) -> BrevoDraft:
    sender = (package or {}).get("sender") if isinstance((package or {}).get("sender"), dict) else {}
    why = (
        problem_with(package) if piece.status == "approved" else "Only an approved newsletter can be made into a draft."
    )
    shown = BrevoDraft(
        subject=_text((package or {}).get("subject")) or None,
        preheader=_text((package or {}).get("previewText")) or None,
        sender=(f"{_text(sender.get('name'))} <{_text(sender.get('email'))}>" if sender else None),
        list_ids=_list_ids(package or {}),
        link=_text(((package or {}).get("link") or {}).get("url")) or None,
        can_create=why is None,
        reason=why,
    )
    if draft:
        shown = shown.model_copy(
            update={
                "campaign_id": draft["campaign_id"],
                "campaign_url": _url(draft["campaign_id"]),
                "made_at": draft["made_at"],
                "updated_at": draft["updated_at"],
                "status_text": STATUS,
            }
        )
    return shown


async def view(session: DbSession, piece: Piece) -> BrevoDraft:
    return view_of(piece, await package_of(session, piece.id), (await drafts_of(session, [piece.id])).get(piece.id))


async def client_for(session: DbSession) -> BrevoCampaigns:
    """Brevo's client from the saved connection (Settings, Integrations). NotConnected when it is off or has no key."""
    return BrevoCampaigns((await values_for(session, "brevo", ("api_key",)))["api_key"])


async def make(
    session: DbSession, piece: Piece, by_id: uuid.UUID | None, now: datetime, client: Any = None
) -> BrevoDraft:
    """Make the draft, or update the one already made. Draft only: create_draft / update_draft / campaign are the only Brevo calls here."""
    package = await package_of(session, piece.id)
    if (why := problem_with(package)) or package is None:
        raise Unprocessable(why or NO_PACKAGE)
    if piece.status != "approved":
        raise Conflict("Only an approved newsletter can be made into a draft.")
    try:
        brevo = client or await client_for(session)
        made = (await drafts_of(session, [piece.id])).get(piece.id)
        sender = package["sender"]
        html, subject, preview = (
            html_of(package),
            _text(package.get("subject")),
            _text(package.get("previewText")) or None,
        )
        if made is None:
            campaign_id = await brevo.create_draft(
                name=(_text(package.get("name")) or subject)[:60],
                subject=subject,
                html=html,
                sender_name=_text(sender.get("name")),
                sender_email=_text(sender.get("email")),
                list_id=_list_ids(package)[0],
                preview_text=preview,
                tag=_text(package.get("tag")) or None,
            )
            did = "created"
        else:
            campaign_id, did = made["campaign_id"], "updated"
            found = await brevo.campaign(campaign_id)
            if found is None:
                raise ToolSaysNo(GONE)
            if (status := _text(found.get("status")).lower()) != "draft":
                raise ToolSaysNo(NOT_A_DRAFT.format(status=status or "unknown"))
            await brevo.update_draft(campaign_id, subject=subject, html=html, preview_text=preview)
            after = await brevo.campaign(campaign_id)  # Brevo, not our own call, says whether it is still a draft
            if after is None or _text(after.get("status")).lower() != "draft":
                raise ToolSaysNo(
                    "After the update Brevo does not show the campaign as a draft, so it is not said to be updated. Check Brevo."
                )
    except NotConnected as error:
        raise Conflict(str(error)) from error
    except ToolSaysNo as error:
        raise Conflict(str(error)) from error
    session.add(
        Event(
            piece_id=piece.id,
            kind=KIND,
            by_id=by_id,
            body=f"{STATUS}. Brevo campaign {campaign_id} ({did}); list {_list_ids(package)[0]}.",
            created_at=now,
        )
    )
    await session.flush()
    return await view(session, piece)
