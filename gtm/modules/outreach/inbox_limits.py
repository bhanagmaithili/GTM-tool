"""What an outreach inbox may do today: the warm-up gate, the ramp, today's count, and a working token (spec 22.2 and 22.3)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError
from gtm.modules.outreach import main_mailbox
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, WARMUP_DAYS
from gtm.modules.sequences import timing
from gtm.platform.secrets import seal, unseal

_i = OutreachInboxRecord
_TOKEN_MARGIN = timedelta(minutes=2)


def warmup_ends(inbox: OutreachInboxRecord) -> datetime:
    return inbox.warmup_started_at + timedelta(days=WARMUP_DAYS)


def ready_from(inbox: OutreachInboxRecord) -> datetime:
    """When it may send campaign email: 21 days into warm-up, or when an admin said so."""
    ends = warmup_ends(inbox)
    return min(inbox.warmup_waived_at, ends) if inbox.warmup_waived_at else ends


def cap_today(inbox: OutreachInboxRecord, outreach: dict[str, Any], now: datetime) -> int:
    """How many it can send today. The ramp runs from when its warm-up ended (the admin's warm-up date plus 21 days, or the waiver if earlier), not from when
    it was connected: an inbox warmed elsewhere with an old warm-up date is at its full cap, and a recent one climbs (Rakesh, 12 Nov)."""
    if inbox.status != INBOX_ACTIVE or now < ready_from(inbox):
        return 0
    full = int(inbox.daily_cap or outreach["inbox_cap"])
    age = (now - ready_from(inbox)).days
    ramp = int(outreach["ramp_week_1"]) if age < 7 else int(outreach["ramp_week_2"]) if age < 14 else full
    return min(ramp, full)


def today_of(conf: dict[str, Any], now: datetime) -> date:
    """Caps count by the workspace's day."""
    return now.replace(tzinfo=timing.UTC).astimezone(timing.zone(conf.get("workspace_timezone"))).date()


def tomorrow_starts(conf: dict[str, Any], now: datetime) -> datetime:
    return timing.day_start(now, timing.zone(conf.get("workspace_timezone"))) + timedelta(days=1)


def roll(inbox: OutreachInboxRecord, today: date) -> None:
    """A new day starts its counts again. Call with the inbox locked before changing them."""
    if inbox.counted_on != today:
        inbox.sent_today, inbox.sent_today_manual, inbox.counted_on = 0, 0, today


def sent_on(inbox: OutreachInboxRecord, today: date) -> tuple[int, int]:
    return (inbox.sent_today, inbox.sent_today_manual) if inbox.counted_on == today else (0, 0)


def room(inbox: OutreachInboxRecord, outreach: dict[str, Any], now: datetime, today: date) -> int:
    sent, manual = sent_on(inbox, today)
    return cap_today(inbox, outreach, now) - sent - manual


def mark_disconnected(inbox: OutreachInboxRecord, error: str, now: datetime) -> None:
    """Google won't take this grant any more. Tokens go, so nothing tries them again."""
    inbox.status, inbox.last_error, inbox.updated_at = INBOX_DISCONNECTED, error, now
    inbox.oauth_refresh_token, inbox.oauth_access_token, inbox.oauth_access_expires_at, inbox.next_send_at = None, None, None, None


def is_alias(inbox: OutreachInboxRecord) -> bool:
    return getattr(inbox, "kind", None) == "alias"


def lost_grant(inbox: OutreachInboxRecord, error: str, now: datetime) -> None:
    """Google won't take the grant behind it. An alias has none of its own: the mailbox it sends through needs reconnecting, and the alias waits for that."""
    if is_alias(inbox):
        inbox.last_error, inbox.updated_at = f"{error} The mailbox it sends through needs reconnecting.", now
        return
    mark_disconnected(inbox, error, now)


async def parent_inbox(session: AsyncSession, inbox: OutreachInboxRecord) -> OutreachInboxRecord | None:
    """The outreach inbox an alias sends through, when its parent is one with its own Google login rather than a mailbox from Connections."""
    if not is_alias(inbox) or inbox.send_via_inbox_id is None:
        return None
    parent = await session.get(_i, inbox.send_via_inbox_id)
    return parent if parent is not None and not is_alias(parent) and parent.user_id == inbox.user_id else None


async def access_token(session: AsyncSession, gmail: Gmail, inbox: OutreachInboxRecord, now: datetime) -> str:
    """A token good for the next couple of minutes, kept so each minute's work doesn't ask Google for a new one. An alias uses the token of the mailbox it was found in (spec 49.4)."""
    if is_alias(inbox):
        if inbox.send_via_inbox_id is not None:
            parent = await parent_inbox(session, inbox)
            if parent is None or parent.status == INBOX_DISCONNECTED:
                raise GmailError("The inbox it sends through needs connecting again.", reconnect=True)
            return await access_token(session, gmail, parent, now)
        return await main_mailbox.access_token(session, gmail, inbox.user_id, now, inbox.send_via_mailbox_id)
    cached = unseal(inbox.oauth_access_token)
    if cached and inbox.oauth_access_expires_at and inbox.oauth_access_expires_at > now + _TOKEN_MARGIN:
        return cached
    refresh = unseal(inbox.oauth_refresh_token)
    if not refresh:
        raise GmailError("This inbox needs connecting again.", reconnect=True)
    tokens = await gmail.refresh(refresh, now)
    inbox.oauth_access_token, inbox.oauth_access_expires_at, inbox.updated_at = seal(tokens.access_token), tokens.expires_at, now
    return tokens.access_token


def mailbox_of(inbox: OutreachInboxRecord) -> Any:
    """The mailbox whose daily limit it shares: for an alias the parent it sends through, for a mailbox of its own itself (its aliases, if it has any, share with it)."""
    return (inbox.send_via_inbox_id or inbox.send_via_mailbox_id) if is_alias(inbox) else inbox.id


def mailbox_used(inboxes: Iterable[OutreachInboxRecord], mailbox_id: Any, today: date) -> int:
    """Outreach today, by the CRM and by hand, from everything that shares one mailbox's limit: its aliases, and the mailbox itself when it's an outreach inbox.
    A rep's own mail from a main address in Connections isn't outreach, so never counts."""
    return sum(sum(sent_on(inbox, today)) for inbox in inboxes if mailbox_id is not None and mailbox_of(inbox) == mailbox_id)


def shared_cap(inbox: OutreachInboxRecord, inboxes: Iterable[OutreachInboxRecord], outreach: dict[str, Any], when: datetime) -> int:
    """The most that goes in a day through the mailbox ``inbox`` shares. Aliases of a mailbox from Connections: the per-main-mailbox limit in
    Settings > Outreach (spec 49.4). An outreach inbox and its aliases: that inbox's own limit for the day, which stays the ceiling."""
    if not is_alias(inbox):
        return cap_today(inbox, outreach, when)
    if inbox.send_via_inbox_id is None:
        return int(outreach["alias_mailbox_cap"])
    parent = next((other for other in inboxes if other.id == inbox.send_via_inbox_id and not is_alias(other)), None)
    return cap_today(parent, outreach, when) if parent is not None else 0


def room_with_mailbox(inbox: OutreachInboxRecord, inboxes: Iterable[OutreachInboxRecord], outreach: dict[str, Any], now: datetime, today: date) -> int:
    """What it can still send today: its own room, and no more than the mailbox it shares has left (spec 49.4). ``inboxes`` are all of the rep's, not only the aliases."""
    inboxes = list(inboxes)
    return min(room(inbox, outreach, now, today), shared_cap(inbox, inboxes, outreach, now) - mailbox_used(inboxes, mailbox_of(inbox), today))
