"""Publish to a tool, Brevo newsletter: an approved newsletter becomes a draft campaign in Brevo, and a person sends it there.

On final approval the CRM makes one draft campaign for the slot's list (never a second while it knows of one). Send test asks Brevo for its own test email, to the slot's
internal addresses only. The hourly check turns the piece Sent only when Brevo says the campaign was sent, and for two weeks after counts the replies in the slot's reply mailbox.

It never sends or schedules a campaign to its list: there is no such button here and the client has no such call. It adds no tracking of its own to the links, changes
nothing in a mailbox, and never keeps, shows or logs a key.
"""
from __future__ import annotations

import json
from html import escape
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Boolean, String, column, func, select, table, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import gmail_search
from gtm.integrations.brevo_campaigns import BrevoCampaigns
from gtm.integrations.brevo_media import BrevoMedia
from gtm.integrations.gmail import GmailError, gmail_client
from gtm.integrations.framer_media import FramerMedia
from gtm.modules.content import image_push, image_refs, page_html
from gtm.modules.content import tool_publish as rules
from gtm.modules.content.draft_placeholders import strip_link_placeholders
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import Action, Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_connect import values_for
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.meetings.repo import internal_domains
from gtm.modules.outreach import inbox_limits, main_mailbox
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import NOT_IN_USE
from gtm.platform.domains import addresses, is_internal_address

SLOT = "marketing.email_publish"
TOOL = "brevo"
WATCH_DAYS = 14
NEEDED = {"list_id": "the Brevo list", "sender_name": "the sender's name", "sender_email": "the sender's address"}
GONE = "The draft is no longer in Brevo. Try again makes a new one."
NO_TEST_ADDRESS = "No internal test address is set on the slot."
NO_REPLY_MAILBOX = "The reply mailbox isn't connected, so replies are not counted."
REPLIES_NOT_READ = "The reply mailbox couldn't be read, so replies were not counted this time."
_OPEN_IN_BREVO = ("draft", "queued", "in_process", "suspended")
_connections = table("user_email_connections", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("email_address", String), column("is_active", Boolean))


_DELIVERY = ("list_id", "sender_name", "sender_email", "reply_to", "test_addresses", "reply_mailbox")


async def delivery_for(session: AsyncSession, piece: Piece, slot: dict[str, Any]) -> dict[str, Any]:
    """The slot's settings with this piece's own newsletter's values over them (an empty value there keeps the slot's). A piece with no newsletter behind it gets the slot's, as before."""
    found = (await session.execute(
        text("SELECT n.list_id, n.sender_name, n.sender_email, n.reply_to, n.test_addresses, n.reply_mailbox FROM content_newsletters n JOIN content_sequence_runs r ON r.sequence_id = n.sequence_id "
             "WHERE r.piece_id = :p OR r.agent_piece_ids @> CAST(:one AS jsonb) ORDER BY r.period_start DESC LIMIT 1"),
        {"p": piece.id, "one": json.dumps([str(piece.id)])},
    )).first()  # fmt: skip
    if found is None:
        return slot
    merged = dict(slot)
    for name, value in zip(_DELIVERY, found, strict=True):
        if value not in (None, "", []):
            merged[name] = value
    return merged


def _text(settings: dict[str, Any], name: str) -> str:
    return str(settings.get(name) or "").strip()


def _missing(settings: dict[str, Any]) -> str | None:
    """What an admin still has to set on the slot, in plain words. None when the three are there."""
    lacking = [words for name, words in NEEDED.items() if not _text(settings, name)]
    return f"An admin needs to set {', '.join(lacking)} on the Brevo newsletter slot." if lacking else None


def _list_id(settings: dict[str, Any]) -> int:
    try:
        return int(_text(settings, "list_id"))
    except ValueError:
        raise ToolSaysNo("The Brevo list on the slot must be the list's number. An admin needs to set it.") from None


_SUBJECT_LINE = re.compile(r"^\s*(?:\*\*)?\s*subject\s*:(?:\*\*)?[^\n]*(?:\n|$)", re.I)


def body_text(text: str) -> str:
    """The newsletter's body as Brevo should show it: a first line that repeats the subject ("Subject: ...", also in bold) is dropped, since the subject goes to Brevo on its own. Any other line, or a Subject line further down, stays."""
    return strip_link_placeholders(_SUBJECT_LINE.sub("", (text or "").lstrip("\r\n"), count=1).lstrip("\r\n"))


def html_of(piece: Piece, text: str | None = None) -> str:
    """The newsletter as the Brevo draft's HTML: everything the editor writes (headings, bold, italic, links, lists, quotes, tables, rules, images) through the SAME renderer the website uses (page_html.render); raw HTML and unsafe links stay inert text. Email clients ignore many styles and need absolute https addresses for images and links."""
    return page_html.render(body_text(piece.body if text is None else text))


def _template_id(settings: dict[str, Any]) -> int | None:
    """The Brevo template an admin saved on the slot (a number), or None: then the newsletter goes as plain HTML, as before."""
    raw = _text(settings, "template_id")
    if not raw:
        return None
    try:
        found = int(raw)
    except ValueError:
        raise ToolSaysNo("The Brevo template on the slot must be the template's number. An admin needs to set it.") from None
    if found < 1:
        raise ToolSaysNo("The Brevo template on the slot must be the template's number. An admin needs to set it.")
    return found


_PLACE = re.compile(r"\{\{\s*params\.(BODY|SUBJECT|TITLE)\s*\}\}")


async def _render(call: Call, template_id: int, piece: Piece, row: Row, text: str | None = None) -> str:
    """The newsletter as the page of the slot's Brevo template: Brevo does not fill a template's {{ params.X }} for a campaign, so the template's own HTML is read here and the three places are filled
    ({{ params.BODY }} with the linked body, {{ params.SUBJECT }} and {{ params.TITLE }} with escaped text). The campaign is then made with that HTML and no template id."""
    template = await call.client.template(template_id)
    if template is None:
        raise ToolSaysNo(f"Template {template_id} was not found in Brevo. An admin needs to check the template number.")
    if template.get("isActive") is False:
        raise ToolSaysNo(f"Template {template_id} is inactive in Brevo: activate it, then try again.")
    html = str(template.get("htmlContent") or "")
    if "BODY" not in {m.group(1) for m in _PLACE.finditer(html)}:
        raise ToolSaysNo(f"Template {template_id} has no {{{{ params.BODY }}}} place, so the newsletter text has nowhere to go. Add it in Brevo.")
    values = {"BODY": html_of(piece, text), "SUBJECT": escape(_subject(piece, row)), "TITLE": escape(piece.title.strip())}
    return _PLACE.sub(lambda m: values[m.group(1)], html)


async def _pushed(call: Call, piece: Piece, row: Row) -> tuple[str, dict[str, str]]:
    """The newsletter's text with each crm-file picture swapped for its Brevo gallery address (the piece keeps its references). Brevo only fetches a public address, so the picture is hosted by Framer first:
    a Brevo draft with pictures needs the Framer connection, and without it nothing is made. No picture: unchanged, nothing called."""
    if not image_refs.found(piece.body):
        return piece.body or "", dict((row.details or {}).get("image_links") or {})
    try:
        framer = (await values_for(call.session, "framer", ("api_key", "project_url")))
    except NotConnected:
        raise ToolSaysNo("A newsletter with pictures needs the Framer connection (Framer hosts the picture before Brevo takes it), and Framer is not connected. Nothing was sent.") from None
    media = FramerMedia(framer["api_key"], framer["project_url"])
    return await image_push.push(call.session, piece.id, piece.body or "", "brevo", [("framer", media.upload_image), ("brevo", call.client.upload_image)], (row.details or {}).get("image_links"))


def _links(links: dict[str, str]) -> dict[str, Any]:
    return {"image_links": links} if links else {}


def _subject(piece: Piece, row: Row) -> str:
    return str((row.details or {}).get("subject") or "").strip() or piece.title.strip()


async def _connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> Any:
    key = (await values_for(session, TOOL, ("api_key",)))["api_key"]
    client = BrevoCampaigns(key)
    if not hasattr(client, "upload_image"):
        client.upload_image = BrevoMedia(key).upload_image  # the gallery upload, only ever called when a draft has a crm-file picture
    return client


async def _why_not(session: AsyncSession, settings: dict[str, Any]) -> str | None:
    try:
        await values_for(session, TOOL, ("api_key",))
    except NotConnected as error:
        return rules.words_of(error)
    return _missing(settings)


async def _start(call: Call, piece: Piece, row: Row) -> Outcome:
    """On final approval: one draft campaign in Brevo. A draft the row already knows of is never made twice."""
    if lacking := _missing(call.settings):
        raise ToolSaysNo(lacking)
    list_id = _list_id(call.settings)
    if not body_text(piece.body).strip():
        raise ToolSaysNo("The newsletter has no text yet, so no draft was made in Brevo.")
    if row.external_id:
        return Outcome(state="staged")
    campaign_id, template_id, links = await _make_draft(call, piece, row, list_id)
    return Outcome(state="staged", external_id=str(campaign_id), note=None, details={**_links(links), "campaign_id": campaign_id, "campaign_url": _campaign_url(campaign_id), "list_id": list_id, **({"template_id": template_id, "rendered": True} if template_id else {})})


async def _make_draft(call: Call, piece: Piece, row: Row, list_id: int) -> tuple[int, int | None, dict[str, str]]:
    """One new draft campaign for the list, from the slot's template when it has one. Returns (Brevo's campaign id, the template id used, the picture links kept for next time). A picture of the piece is put in Brevo's gallery first, and ANY trouble with it means no draft is made."""
    template_id = _template_id(call.settings)
    text, links = await _pushed(call, piece, row)
    html = await _render(call, template_id, piece, row, text) if template_id else html_of(piece, text)
    campaign_id = await call.client.create_draft(
        name=piece.title.strip()[:200], subject=_subject(piece, row), html=html, sender_name=_text(call.settings, "sender_name"), sender_email=_text(call.settings, "sender_email"),
        list_id=list_id, reply_to=_text(call.settings, "reply_to") or None,   # no campaign tag: Brevo plans without the tag option refuse the draft; the stored campaign id finds it again
    )  # fmt: skip
    return campaign_id, template_id, links


async def internal_only(session: AsyncSession, given: Any) -> list[str]:
    """The addresses on the workspace's own domains (Settings: internal domains). Every other address is dropped."""
    internal = await internal_domains(session)
    found = [address for value in (given if isinstance(given, list | tuple) else [given]) for address in addresses(value)]
    return list(dict.fromkeys(address for address in found if is_internal_address(address, internal)))


READBACK_GONE = "Brevo no longer has the campaign after the update, so it is not said to be updated. Check Brevo."
READBACK_NOT_DRAFT = "After the update Brevo shows the campaign as {status}, not a draft, so it is not said to be updated. Check it in Brevo."
TEMPLATE_STALE = "This draft was made before the Brevo template was set, and Brevo cannot turn a plain draft into a template one. Use Create the draft again to make a new draft from the template."
BREVO_APP = "https://app.brevo.com"
NOT_A_DRAFT = "That campaign is no longer a draft in Brevo ({status}), so nothing was changed. Edit it in Brevo."


async def _update(call: Call, piece: Piece, row: Row) -> Outcome:
    """Update the Brevo draft: push the piece's current text (and subject) into the campaign, only while Brevo still has it as a draft. It never sends or schedules."""
    if not row.external_id:
        raise ToolSaysNo(GONE)
    id_ = int(row.external_id)
    if _slot_template(call.settings) and not (row.details or {}).get("rendered"):
        return Outcome(note=TEMPLATE_STALE, details={"template_stale": True})  # nothing is sent to Brevo: the update would only change its text, not give it the template
    campaign = await call.client.campaign(id_)
    if campaign is None:
        return _blocked(GONE)
    status = str(campaign.get("status") or "").lower()
    if status != "draft":
        return _blocked(NOT_A_DRAFT.format(status=status or "unknown"), status)
    if not body_text(piece.body).strip():
        raise ToolSaysNo("The newsletter has no text yet, so nothing was changed in Brevo.")
    text, links = await _pushed(call, piece, row)  # a picture of the piece goes to Brevo's gallery first; any trouble = nothing is changed in Brevo
    if (row.details or {}).get("template_id"):
        await call.client.update_draft(id_, subject=_subject(piece, row), html=await _render(call, int(row.details["template_id"]), piece, row, text))
    else:
        await call.client.update_draft(id_, subject=_subject(piece, row), html=html_of(piece, text))
    after = await call.client.campaign(id_)  # read it back: Brevo, not our own call, says whether it is still a draft
    if after is None:
        return _blocked(READBACK_GONE)
    now_status = str(after.get("status") or "").lower()
    if now_status != "draft":
        return _blocked(READBACK_NOT_DRAFT.format(status=now_status or "unknown"), now_status)
    return Outcome(note="", details={**_links(links), "draft_updated_at": call.now.isoformat(), "update_blocked": False})  # "" clears an older note (a refusal that no longer holds)


def _slot_template(settings: dict[str, Any]) -> int | None:
    try:
        return _template_id(settings)
    except ToolSaysNo:
        return None


async def _recreate(call: Call, piece: Piece, row: Row) -> Outcome:
    """Create the draft again: a NEW campaign from the slot's template for a piece whose draft was made as plain HTML before the template was set. The old campaign is left untouched in Brevo."""
    if not row.external_id:
        raise ToolSaysNo(GONE)
    if not _slot_template(call.settings):
        raise ToolSaysNo("No Brevo template is set on the slot, so there is nothing to make the draft from.")
    if lacking := _missing(call.settings):
        raise ToolSaysNo(lacking)
    if not body_text(piece.body).strip():
        raise ToolSaysNo("The newsletter has no text yet, so no draft was made in Brevo.")
    old = row.external_id
    campaign_id, template_id, links = await _make_draft(call, piece, row, _list_id(call.settings))
    return Outcome(external_id=str(campaign_id), note="", details={**_links(links), "campaign_id": campaign_id, "campaign_url": _campaign_url(campaign_id), "previous_campaign_id": int(old), "list_id": _list_id(call.settings), "template_id": template_id, "rendered": bool(template_id), "template_stale": False, "update_blocked": False, "brevo_status": "draft"})


def _may_recreate(row: Row, settings: dict[str, Any]) -> bool:
    """Create the draft again shows for a draft that was not made from the template's rendered HTML: one made before the slot had a template, or by the first template route (a template id and params, which Brevo never filled in). The slot has a template now and the row was not rendered from it, at once, without a refusal first; and when the check flagged it. Never for a campaign Brevo no longer has as a draft."""
    details = row.details or {}
    if details.get("update_blocked"):
        return False
    return bool(details.get("template_stale")) or bool(_slot_template(settings) and not details.get("rendered"))


def _campaign_url(campaign_id: Any) -> str:
    return f"{BREVO_APP}/marketing-campaign/edit/{int(campaign_id)}"


def _blocked(note: str, status: str | None = None) -> Outcome:
    """Nothing is said to have been updated: the note says what Brevo shows, and the Update button goes away (a person edits it in Brevo)."""
    return Outcome(note=note, details={"update_blocked": True, **({"brevo_status": status} if status else {})})


async def _test(call: Call, piece: Piece, row: Row) -> Outcome:
    """Send test: Brevo's own test of the draft, to the slot's internal addresses only."""
    if not row.external_id:
        raise ToolSaysNo(GONE)
    to = await internal_only(call.session, call.settings.get("test_addresses"))
    if not to:
        raise ToolSaysNo(NO_TEST_ADDRESS)
    await call.client.send_test(int(row.external_id), to)
    return Outcome(details={"test_sent_at": call.now.isoformat(), "test_sent_to": to})


def _sent_at(value: Any) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.astimezone(timezone.utc).replace(tzinfo=None) if when.tzinfo else when


def _recipients(campaign: dict[str, Any]) -> int | None:
    stats = campaign.get("statistics")
    if not isinstance(stats, dict):
        return None
    for found in ((stats.get("globalStats") or {}).get("sent"), sum(int((one or {}).get("sent") or 0) for one in stats.get("campaignStats") or [])):
        if isinstance(found, int) and found > 0:
            return found
    return None


async def reply_token(session: AsyncSession, address: str, now: datetime) -> str | None:
    """A read token for the reply mailbox when it is connected here: an outreach inbox, or a mailbox from Settings, Connections. None when it isn't."""
    wanted = address.strip().lower()
    gmail = gmail_client()
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(func.lower(OutreachInboxRecord.email) == wanted, OutreachInboxRecord.status.not_in(NOT_IN_USE)).order_by(OutreachInboxRecord.kind.desc()))).all()
    if inboxes:
        return await inbox_limits.access_token(session, gmail, inboxes[0], now)
    found = (await session.execute(select(_connections.c.id, _connections.c.user_id).where(func.lower(_connections.c.email_address) == wanted, _connections.c.is_active.is_(True)).limit(1))).first()
    return await main_mailbox.access_token(session, gmail, found.user_id, now, found.id) if found else None


async def _replies(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """For a sent newsletter still being watched: how many answers ("Re: <subject>") reached the reply mailbox since it went out. Read-only; a mailbox problem is a note."""
    mailbox = _text(call.settings, "reply_mailbox")
    if not mailbox:
        return None
    details = row.details or {}
    try:
        token = await reply_token(call.session, mailbox, call.now)
        if token is None:
            return Outcome(details={"replies_note": NO_REPLY_MAILBOX})
        query = gmail_search.reply_query(str(details.get("sent_subject") or "") or _subject(piece, row), row.live_at or call.now)
        ids = await gmail_search.message_ids(gmail_client(), token, query)
    except GmailError:
        return Outcome(details={"replies_note": REPLIES_NOT_READ})
    return Outcome(details={"replies": len(ids), "replies_checked_at": call.now.isoformat(), **({"replies_note": None} if details.get("replies_note") else {})})


async def _check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read-only. Staged: has a person sent it in Brevo, or is the draft gone. Live and watched: count the replies."""
    if row.state == "live":
        return await _replies(call, piece, row)
    if not row.external_id:
        return Outcome(state="failed", note=GONE)
    campaign = await call.client.campaign(int(row.external_id))
    if campaign is None:
        row.external_id = None  # an Outcome can't clear it; with it gone, Try again makes a new draft
        return Outcome(state="failed", note=GONE)
    status = str(campaign.get("status") or "").lower()
    if status == "sent":
        details: dict[str, Any] = {"brevo_status": status, "watch_until": (call.now + timedelta(days=WATCH_DAYS)).isoformat()}
        if (recipients := _recipients(campaign)) is not None:
            details["recipients"] = recipients
        if sent_subject := str(campaign.get("subject") or "").strip():
            details["sent_subject"] = sent_subject[:500]
        link = str(campaign.get("shareLink") or "").strip()
        return Outcome(state="live", at=_sent_at(campaign.get("sentDate")), url=link or None, note=None, details=details)
    if status not in _OPEN_IN_BREVO:
        return None
    return Outcome(details={"campaign_url": _campaign_url(row.external_id), "brevo_status": status, "update_blocked": status != "draft", "template_stale": status == "draft" and bool(_slot_template(call.settings)) and not (row.details or {}).get("rendered")})


async def _connected(session: AsyncSession) -> bool:
    """Is the tool's connection saved and on? While it is not, the piece is posted by hand as with the slot off (no failed row, no red panel)."""
    try:
        await values_for(session, TOOL, ("api_key",))
    except NotConnected:
        return False
    return True


ADAPTER = Adapter(
    connected=_connected, slot=SLOT, label="Brevo newsletter", kinds=("newsletter",), first_state="staged", connect=_connect, check=_check, start=_start, why_not=_why_not,
    actions=(Action("test", "Send test", ("staged",), _test, who="author", fails_row=False),
             Action("recreate", "Create the draft again", ("staged",), _recreate, who="author", fails_row=False, when_settings=_may_recreate,
                    confirm="This makes a NEW draft in Brevo from the template. The old draft stays in Brevo untouched (delete it there if you do not need it). Nothing is sent or scheduled."),
             Action("update", "Update the Brevo draft", ("staged",), _update, who="author", fails_row=False, when=lambda row: not (row.details or {}).get("update_blocked"), confirm="This puts the newsletter's current text into the draft in Brevo. It stays a draft: nothing is sent or scheduled."),),  # deliberately no action that sends the campaign to its list: a person does that in Brevo
    setting_names=("list_id", "sender_name", "sender_email", "reply_to", "test_addresses", "reply_mailbox", "template_id"), detail_names=("subject",),
    delivery=delivery_for, words={"staged": "Draft in Brevo", "live": "Sent", "failed": "Not in Brevo"},
)  # fmt: skip
