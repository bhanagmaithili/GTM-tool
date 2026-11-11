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
    """Google won't take the grant behind it. An alias has none of its own: its main mailbox needs reconnecting, and the alias waits for that."""
    if is_alias(inbox):
        inbox.last_error, inbox.updated_at = f"{error} Your main mailbox needs reconnecting in Settings > Connections.", now
        return
    mark_disconnected(inbox, error, now)


async def access_token(session: AsyncSession, gmail: Gmail, inbox: OutreachInboxRecord, now: datetime) -> str:
    """A token good for the next couple of minutes, kept so each minute's work doesn't ask Google for a new one. An alias uses its main mailbox's (spec 49.4)."""
    if is_alias(inbox):
        return await main_mailbox.access_token(session, gmail, inbox.user_id, now)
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
    """The main mailbox an alias sends through, whose daily limit it shares with its other aliases. None for a mailbox of its own."""
    return inbox.send_via_mailbox_id if is_alias(inbox) else None


def mailbox_used(inboxes: Iterable[OutreachInboxRecord], mailbox_id: Any, today: date) -> int:
    """Outreach from all of a main mailbox's aliases today, by the CRM and by hand. The rep's own mail from the main address isn't outreach, so never counts."""
    return sum(sum(sent_on(inbox, today)) for inbox in inboxes if mailbox_id is not None and mailbox_of(inbox) == mailbox_id)


def room_with_mailbox(inbox: OutreachInboxRecord, inboxes: Iterable[OutreachInboxRecord], outreach: dict[str, Any], now: datetime, today: date) -> int:
    """What it can still send today: its own room, and for an alias no more than its main mailbox has left across its aliases (spec 49.4)."""
    left = room(inbox, outreach, now, today)
    mailbox = mailbox_of(inbox)
    if mailbox is None:
        return left
    return min(left, int(outreach["alias_mailbox_cap"]) - mailbox_used(inboxes, mailbox, today))
