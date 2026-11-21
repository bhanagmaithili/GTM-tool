"""What a new-flow channel's "Content template" says, handed to the Studio agent as extra, optional input on the draft call (Phase 1: fields that were stored but read by nothing).

Only for a channel whose new flow is ON (``mp_channel.new_flow``); every other channel gets exactly the payload it got before, key for key. Nothing here is required by the contract (``agent_contract.OPTIONAL_INPUTS``): an
agent that does not read a key simply ignores it, and a payload without them is still complete. Nothing is sent, spent or written here: it only adds keys to a payload that is about to be built anyway.

VOICE  ``voice_style`` (beacon | founder | customer_story) and ``voice_style_label`` ("Founder voice"), at the top level and in ``request``. It is NOT ``author_voice`` (that is whose words, a person); the live Studio Draft agent
reads no voice_style key today, so it reaches the stub or a real agent only as input.
CHECKER  ``checker`` ("long") and ``checker_label`` ("Long-form checker"), same places, only when the channel names a checker that exists (content.checkers); None, unset or "social" (not built) passes nothing.
BYLINE + CTA LINK  on the PACKAGE call only (``add_to_package``): ``byline`` {kind, label, name} and ``cta`` {route, destination_url, text}. The piece's own byline person and call to action (E2: byline_id, cta_text, cta_route) win; the channel's Byline
(author | founder | company) and Call-to-action link are only the default, for a channel on the new flow. A link that is not an http(s) address is ignored. Framer's own collection mapping is already consumed (tool_publish_framer).
PIECE TYPE  the channel's Piece type becomes the call's ``format`` and ``request.asset_type`` (the mapping, in one place: content.piece_types); a channel with no Piece type keeps the piece kind it always sent.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

VOICES = {"beacon": "Beacon voice", "founder": "Founder voice", "customer_story": "Customer-story voice"}  # the channel setup's Voice choices (marketing_plan.setup_spec CONTENT)
DRAFT_STAGES_OFF = ("package", "recheck")  # the package and re-check calls are not drafts: they are left as they are


async def template_of(session: AsyncSession, channel: str | None) -> dict[str, Any] | None:
    """The channel's Content template setting, or None when its new flow is off (or it is not a registry channel)."""
    from gtm.modules.content import piece_fields  # lazy: the content package imports content_sequences

    record = piece_fields.record_of(await piece_fields.records(session), channel)
    return dict(((record.setup or {}).get("sections") or {}).get("Content template") or {}) if record is not None else None


def voice_inputs(template: dict[str, Any]) -> dict[str, Any]:
    key = str(template.get("voice") or "")
    return {"voice_style": key, "voice_style_label": VOICES[key]} if key in VOICES else {}


def checker_inputs(template: dict[str, Any]) -> dict[str, Any]:
    from gtm.modules.content import checkers  # lazy: the content package imports content_sequences

    label = checkers.label_of(template.get("checker"))
    return {"checker": str(template["checker"]), "checker_label": label} if label else {}


async def add_to(session: AsyncSession, payload: dict[str, Any], channel: str | None, stage: str | None) -> None:
    """Add the channel template's optional inputs to a draft call's payload (top level and ``request``). A channel with the new flow off, or a package or re-check call, is left untouched."""
    if stage in DRAFT_STAGES_OFF or (template := await template_of(session, channel)) is None:
        return
    extra = {**voice_inputs(template), **checker_inputs(template)}
    payload.update(extra)
    if isinstance(payload.get("request"), dict):
        payload["request"].update(extra)
    from gtm.modules.content import piece_types  # lazy: the content package imports content_sequences

    if word := piece_types.format_of(template.get("piece_type")):
        payload["format"] = word
        if isinstance(payload.get("request"), dict):
            payload["request"]["asset_type"] = word


BYLINES = {"author": "The author", "founder": "A founder", "company": "The company"}  # the channel setup's Byline choices (marketing_plan.setup_spec CONTENT)
COMPANY = "Beacon"


def _web(value: object) -> str | None:
    text = str(value or "").strip()
    return text if text.lower().startswith(("http://", "https://")) else None


async def add_to_package(session: AsyncSession, payload: dict[str, Any], piece: Any) -> None:
    """Add the byline and call to action the package should carry. Only for a piece whose channel is on the new flow; any other piece's package call is exactly what it was. The piece's own byline person and call to action
    win over the channel's defaults; a founder byline names nobody unless the piece itself names one (the channel can say \"a founder\", not which)."""
    from gtm.platform.identity import UserRecord  # lazy: keeps this module light for the worker's import order

    if (template := await template_of(session, piece.channel)) is None:
        return
    kind = str(template.get("byline") or "")
    if kind in BYLINES or piece.byline_id is not None:
        who = piece.byline_id or (piece.author_id if kind == "author" else None)
        user = await session.get(UserRecord, who) if who else None
        name = user.name if user is not None else (COMPANY if kind == "company" else None)
        payload["byline"] = {"kind": kind if kind in BYLINES else "author", "label": BYLINES.get(kind, BYLINES["author"]), "name": name or None}
    cta = dict(payload.get("cta") or {})
    own_route, link = str(piece.cta_route or "").strip(), _web(template.get("cta_link"))
    if _web(own_route):
        cta.update(route="custom", destination_url=own_route)  # the piece's own address
    elif own_route:
        cta["route"] = own_route  # a route name the piece chose (its destination, if any, stays as it was)
    elif link:
        cta.update(route="custom", destination_url=link)  # the channel's default link
    if piece.cta_text:
        cta["text"] = piece.cta_text
    if cta:
        payload["cta"] = cta
