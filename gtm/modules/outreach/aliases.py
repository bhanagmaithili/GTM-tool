"""Connecting a send-as alias of a mailbox the rep has connected as an outreach identity (spec 49.3): no second Google login.

The mailbox it hangs off, its parent, is any the rep connected: one in Settings > Connections (beacon.li, or an outreach domain such as
beaconli.com), or an outreach inbox with a Google login of its own (Rakesh, 12 Nov: "add aliases support for beaconli.com as well").
Gmail's sendAs list, read through each parent, says which addresses it may send as. The alias keeps the parent it was found in. Only a verified one on an outreach domain can be
chosen, and only by the rep themselves, through their own consent: an admin sees every identity and never adds one for someone else.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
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
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_FOUND, INBOX_PAUSED, INBOX_WARMING
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.secrets import unseal

_i = OutreachInboxRecord
ALIAS, MAILBOX = "alias", "mailbox"
NOT_IN_PARTNERSHIPS = "Aliases aren't switched on for Partnerships yet."
_UNVERIFIED = "Gmail hasn't verified it yet. Finish verifying it in Gmail, under Settings > Accounts > Send mail as."
_PROTECTED = "It's on beacon.li, and outreach never goes from beacon.li."
_OTHER_DOMAIN = "It isn't on an outreach domain in Settings > Outreach."
_MAIN = "That's the main address of the mailbox. Outreach goes from an alias of it."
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


@dataclass(frozen=True)
class Parent:
    """A mailbox aliases can hang off: one from Settings > Connections, or (``inbox``) an outreach inbox with its own Google login."""

    id: uuid.UUID
    email: str
    healthy: bool
    can_send_as: bool
    inbox: OutreachInboxRecord | None = None

    @property
    def via(self) -> tuple[uuid.UUID | None, uuid.UUID | None]:
        """What an alias of it keeps: (send_via_mailbox_id, send_via_inbox_id)."""
        return (None, self.id) if self.inbox is not None else (self.id, None)

    @property
    def readable(self) -> bool:
        return self.healthy and self.can_send_as


async def parents(session: AsyncSession, user_id: uuid.UUID) -> list[Parent]:
    """Every mailbox of theirs an alias can go through: the ones in Connections first (the first connected first), then their outreach inboxes."""
    found = [Parent(main.id, main.email, main.healthy, main.can_send_as) for main in await main_mailbox.all_of(session, user_id)]
    seen = {parent.email for parent in found}
    for inbox in (await session.scalars(select(_i).where(_i.user_id == user_id, _i.kind != ALIAS, _i.status.not_in((INBOX_DISCONNECTED, INBOX_FOUND))).order_by(_i.created_at, _i.id))).all():
        if inbox.email.lower() in seen:
            continue  # connected both ways: the one in Connections carries its aliases
        scopes = set(inbox.scopes or [])
        found.append(Parent(inbox.id, inbox.email.lower(), bool(unseal(inbox.oauth_refresh_token)), main_mailbox.SEND_SCOPE in scopes and main_mailbox.SETTINGS_SCOPE in scopes, inbox))
    return found


async def parent_token(session: AsyncSession, gmail: Gmail, user_id: uuid.UUID, parent: Parent, now: datetime) -> str:
    if parent.inbox is not None:
        return await limits.access_token(session, gmail, parent.inbox, now)
    return await main_mailbox.access_token(session, gmail, user_id, now, parent.id)


async def _read(session: AsyncSession, actor: Actor, gmail: Gmail, now: datetime) -> tuple[AliasOptions, dict[str, tuple[dict[str, Any], Parent]]]:
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    mine = await parents(session, actor.user_id)
    first = mine[0].email if mine else None
    if partnerships_off(session, actor, outreach):
        return AliasOptions(state="blocked", main_email=first, note=NOT_IN_PARTNERSHIPS), {}
    readable = [parent for parent in mine if parent.readable]
    if not readable:
        if waiting := next((parent for parent in mine if parent.healthy), None):
            return AliasOptions(state="needs_consent", main_email=waiting.email, note=main_mailbox.NEEDS_CONSENT), {}
        return AliasOptions(state="no_mailbox", main_email=first, note=main_mailbox.RECONNECT_FIRST), {}
    if reason := blocked_reason(actor, outreach):
        return AliasOptions(state="blocked", main_email=readable[0].email, note=reason), {}
    listed = {str(item).lower() for item in outreach["domains"]}
    # One found for this rep is theirs to turn on, not taken.
    taken = {email.lower() for email in (await session.scalars(select(_i.email).where(_i.status != INBOX_DISCONNECTED, ~((_i.user_id == actor.user_id) & (_i.status == INBOX_FOUND))))).all()}
    chosen: dict[str, AliasOption] = {}
    by_address: dict[str, tuple[dict[str, Any], Parent]] = {}
    read, errors = [], []
    for parent in readable:
        try:
            found = await gmail.send_as_list(await parent_token(session, gmail, actor.user_id, parent, now))
        except GmailError as error:
            errors.append(error)
            continue
        read.append(parent.email)
        for item in found:
            address = str(item.get("sendAsEmail") or "").strip().lower()
            if not address:
                continue
            reason = _why_not(address, item.get("verificationStatus") == "accepted", bool(item.get("isPrimary")), parent.email, listed, taken)
            # Listed under two of their mailboxes: the one it can be used through, else the first.
            if address in chosen and (chosen[address].usable or reason is not None):
                continue
            by_address[address] = (item, parent)
            chosen[address] = AliasOption(address=address, display_name=item.get("displayName") or None, usable=reason is None, reason=reason, through=parent.email)
    await session.commit()
    if not read:
        # None of their mailboxes could be read.
        if any(error.reconnect or error.status == 403 for error in errors):
            return AliasOptions(state="needs_consent", main_email=readable[0].email, note=main_mailbox.NEEDS_CONSENT), {}
        raise Unprocessable(str(errors[0])) from None
    options = sorted(chosen.values(), key=lambda option: (not option.usable, option.address))
    return AliasOptions(state="ready", main_email=read[0], mailboxes=read, options=options), by_address


async def options(session: AsyncSession, actor: Actor, gmail: Gmail, now: datetime) -> AliasOptions:
    """What the rep's connected mailboxes can send as, each with whether it can be an outreach identity and why not."""
    found, _ = await _read(session, actor, gmail, now)
    return found


async def add(session: AsyncSession, actor: Actor, gmail: Gmail, address: str, now: datetime) -> InboxesOverview:
    """Picking one makes it an identity: active at once on an already warmed domain, else warming, with Gmail's signature and name for it."""
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    found, by_address = await _read(session, actor, gmail, now)
    if found.state != "ready":
        raise Conflict(found.note or "An alias can't be added now.")
    address = address.strip().lower()
    option = next((item for item in found.options if item.address == address), None)
    if option is None:
        raise Unprocessable("Gmail doesn't list that address as an alias of a mailbox you've connected.")
    if not option.usable:
        raise Unprocessable(option.reason or "That alias can't be used.")
    item, parent = by_address[address]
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
    inbox.kind, inbox.send_as_address, inbox.alias_verified_at = ALIAS, address, now
    inbox.send_via_mailbox_id, inbox.send_via_inbox_id = parent.via
    inbox.from_name, inbox.signature = item.get("displayName") or None, text_of_signature(item.get("signature"))
    inbox.last_error, inbox.updated_at = None, now
    await session.commit()
    return await overview(session, actor, now)
