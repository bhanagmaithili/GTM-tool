"""Connecting a send-as alias of the rep's main beacon.li mailbox as an outreach identity (spec 49.3): no second Google login.

Gmail's sendAs list, read through the main mailbox, says which addresses it may send as. Only a verified one on an outreach domain can be
chosen, and only by the rep themselves, through their own consent: an admin sees every identity and never adds one for someone else.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, text_of_signature
from gtm.modules.outreach import inbox_limits as limits, main_mailbox
from gtm.modules.outreach.alias_schemas import AliasOption, AliasOptions
from gtm.modules.outreach.inboxes import already_warmed, blocked_reason, overview
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.schemas import InboxesOverview
from gtm.modules.outreach.settings import PROTECTED_DOMAIN
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_FOUND, INBOX_PAUSED, INBOX_WARMING, NOT_IN_USE
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable

_i = OutreachInboxRecord
ALIAS, MAILBOX = "alias", "mailbox"
NOT_IN_PARTNERSHIPS = "Aliases aren't switched on for Partnerships yet."
_UNVERIFIED = "Gmail hasn't verified it yet. Finish verifying it in Gmail, under Settings > Accounts > Send mail as."
_PROTECTED = "It's on beacon.li, and outreach never goes from beacon.li."
_OTHER_DOMAIN = "It isn't on an outreach domain in Settings > Outreach."
_MAIN = "That's your main address. Outreach goes from an alias of it."
_TAKEN = "It's already an outreach identity."


def partnerships_off(session: AsyncSession, actor: Actor, outreach: dict[str, Any]) -> bool:
    """Built for both workspaces, and off in Partnerships until Rakesh switches it on (spec 49, Applies to)."""
    if outreach.get("aliases_in_partnerships"):
        return False
    return workspace.current(session) == workspace.PARTNER or (workspace.CAPABILITY in actor.capabilities and not actor.is_admin)


def _why_not(address: str, verified: bool, primary: bool, main: str, listed: set[str], taken: set[str]) -> str | None:
    domain = address.rpartition("@")[2]
    if primary or address == main:
        return _MAIN
    if domain == PROTECTED_DOMAIN or root_domain(domain) == PROTECTED_DOMAIN:
        return _PROTECTED
    if domain not in listed and root_domain(domain) not in listed:
        return _OTHER_DOMAIN
    if not verified:
        return _UNVERIFIED
    if address in taken:
        return _TAKEN
    return None


async def _mine(session: AsyncSession, user_id: uuid.UUID) -> int:
    return await session.scalar(select(func.count()).select_from(_i).where(_i.user_id == user_id, _i.status.not_in(NOT_IN_USE))) or 0


async def _read(session: AsyncSession, actor: Actor, gmail: Gmail, now: datetime) -> tuple[AliasOptions, dict[str, dict[str, Any]], main_mailbox.MainMailbox | None]:
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    main = await main_mailbox.of(session, actor.user_id)
    if partnerships_off(session, actor, outreach):
        return AliasOptions(state="blocked", main_email=main.email if main else None, note=NOT_IN_PARTNERSHIPS), {}, main
    if main is None or not main.healthy:
        return AliasOptions(state="no_mailbox", main_email=main.email if main else None, note=main_mailbox.RECONNECT_FIRST), {}, main
    if not main.can_send_as:
        return AliasOptions(state="needs_consent", main_email=main.email, note=main_mailbox.NEEDS_CONSENT), {}, main
    if reason := blocked_reason(actor, outreach, await _mine(session, actor.user_id)):
        return AliasOptions(state="blocked", main_email=main.email, note=reason), {}, main
    try:
        token = await main_mailbox.access_token(session, gmail, actor.user_id, now)
        found = await gmail.send_as_list(token)
    except GmailError as error:
        await session.commit()
        if error.reconnect or error.status == 403:
            return AliasOptions(state="needs_consent", main_email=main.email, note=main_mailbox.NEEDS_CONSENT), {}, main
        raise Unprocessable(str(error)) from None
    await session.commit()
    listed = {str(item).lower() for item in outreach["domains"]}
    # One found for this rep is theirs to turn on, not taken.
    taken = {email.lower() for email in (await session.scalars(select(_i.email).where(_i.status != INBOX_DISCONNECTED, ~((_i.user_id == actor.user_id) & (_i.status == INBOX_FOUND))))).all()}
    options, by_address = [], {}
    for item in found:
        address = str(item.get("sendAsEmail") or "").strip().lower()
        if not address:
            continue
        reason = _why_not(address, item.get("verificationStatus") == "accepted", bool(item.get("isPrimary")), main.email, listed, taken)
        by_address[address] = item
        options.append(AliasOption(address=address, display_name=item.get("displayName") or None, usable=reason is None, reason=reason))
    options.sort(key=lambda option: (not option.usable, option.address))
    return AliasOptions(state="ready", main_email=main.email, options=options), by_address, main


async def options(session: AsyncSession, actor: Actor, gmail: Gmail, now: datetime) -> AliasOptions:
    """What the rep's main mailbox can send as, each with whether it can be an outreach identity and why not."""
    found, _, _ = await _read(session, actor, gmail, now)
    return found


async def add(session: AsyncSession, actor: Actor, gmail: Gmail, address: str, now: datetime) -> InboxesOverview:
    """Picking one makes it an identity: active at once on an already warmed domain, else warming, with Gmail's signature and name for it."""
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    found, by_address, main = await _read(session, actor, gmail, now)
    if found.state != "ready" or main is None:
        raise Conflict(found.note or "An alias can't be added now.")
    address = address.strip().lower()
    option = next((item for item in found.options if item.address == address), None)
    if option is None:
        raise Unprocessable("Gmail doesn't list that address as an alias of your mailbox.")
    if not option.usable:
        raise Unprocessable(option.reason or "That alias can't be used.")
    item = by_address[address]
    outreach = outreach_settings(await engine.settings(session))
    domain = address.rpartition("@")[2]
    inbox = await session.scalar(select(_i).where(func.lower(_i.email) == address, _i.user_id == actor.user_id))
    if inbox is None or inbox.status == INBOX_FOUND:
        # New, or found in Gmail and turned on now: its warm-up (if any) starts from this click.
        if inbox is None:
            inbox = _i(id=uuid.uuid4(), user_id=actor.user_id, email=address, domain=domain, created_at=now, scopes=[])
            session.add(inbox)
        inbox.status, inbox.warmup_started_at, inbox.warmup_waived_at = INBOX_WARMING, now, None
        if already_warmed(domain, outreach):
            inbox.status, inbox.warmup_waived_at = INBOX_ACTIVE, now
    else:
        # Added again after a disconnect: a pause stays until an admin lifts it.
        inbox.status = INBOX_PAUSED if inbox.paused_reason else INBOX_ACTIVE if now >= limits.ready_from(inbox) else INBOX_WARMING
    inbox.kind, inbox.send_via_mailbox_id, inbox.send_as_address, inbox.alias_verified_at = ALIAS, main.id, address, now
    inbox.from_name, inbox.signature = item.get("displayName") or None, text_of_signature(item.get("signature"))
    inbox.last_error, inbox.updated_at = None, now
    await session.commit()
    return await overview(session, actor, now)
