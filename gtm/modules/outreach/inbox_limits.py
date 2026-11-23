"""What an outreach inbox may do today: the warm-up gate, the ramp, today's count, and a working token (spec 22.2 and 22.3)."""
from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError
from gtm.modules.me import work_zone
from gtm.modules.outreach import main_mailbox
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_PAUSED, WARMUP_DAYS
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


def today_of(conf: dict[str, Any], now: datetime, rep_zone: str | None = None) -> date:
    """The day an inbox's counts belong to: the owning rep's work zone when they have set one, else the workspace's. Pass the zone of the inbox's owner;
    for many inboxes use ``Days``, so no caller counts one inbox by the workspace's day while another uses the rep's."""
    return now.replace(tzinfo=timing.UTC).astimezone(timing.zone(rep_zone, conf.get("workspace_timezone") or "UTC")).date()


def tomorrow_starts(conf: dict[str, Any], now: datetime, rep_zone: str | None = None) -> datetime:
    return timing.day_start(now, timing.zone(rep_zone, conf.get("workspace_timezone") or "UTC")) + timedelta(days=1)


class Days:
    """Each inbox's day: that of the rep who owns it (users.work_timezone), the workspace's for a rep with none. Built once per request or minute with the
    zones of the reps involved (``days_for``), then handed to ``roll``, ``sent_on``, ``room`` and the rest in place of a date.

    ``inbox.counted_on`` stores a plain date, the owner's local day when the count was last rolled. It is compared with the date in the owner's CURRENT zone,
    so when a rep changes zone mid-day the dates may differ and the counts start again: at most one extra window of sending in that day (never a lost one).
    Nothing is rewritten when the zone changes."""

    def __init__(self, conf: dict[str, Any], now: datetime, zones: Mapping[uuid.UUID, str] | None = None) -> None:
        self.conf, self.now, self.zones = conf, now, dict(zones or {})

    def on(self, moment: datetime, user_id: uuid.UUID | None) -> date:
        return today_of(self.conf, moment, self.zones.get(user_id) if user_id else None)

    def of(self, inbox: OutreachInboxRecord) -> date:
        """Today for this inbox."""
        return self.on(self.now, inbox.user_id)

    def tomorrow_starts(self, moment: datetime, user_id: uuid.UUID | None) -> datetime:
        return tomorrow_starts(self.conf, moment, self.zones.get(user_id) if user_id else None)


async def days_for(session: AsyncSession, conf: dict[str, Any], now: datetime, user_ids: Iterable[uuid.UUID | None]) -> Days:
    """The day of each of these reps' inboxes. One read, however many reps."""
    return Days(conf, now, await work_zone.of_reps(session, user_ids))


def _on(today: "date | Days", inbox: OutreachInboxRecord) -> date:
    return today.of(inbox) if isinstance(today, Days) else today


def roll(inbox: OutreachInboxRecord, today: "date | Days") -> None:
    """A new day starts its counts again. Call with the inbox locked before changing them."""
    day = _on(today, inbox)
    if inbox.counted_on != day:
        inbox.sent_today, inbox.sent_today_manual, inbox.counted_on = 0, 0, day


def sent_on(inbox: OutreachInboxRecord, today: "date | Days") -> tuple[int, int]:
    return (inbox.sent_today, inbox.sent_today_manual) if inbox.counted_on == _on(today, inbox) else (0, 0)


def room(inbox: OutreachInboxRecord, outreach: dict[str, Any], now: datetime, today: "date | Days") -> int:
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
    """The mailbox an alias sends through, whose aliases share one daily limit. None for a mailbox of its own, which shares with nobody: an outreach
    inbox keeps its own limit, and its aliases together have theirs (Rakesh, 12 Nov)."""
    return (inbox.send_via_inbox_id or inbox.send_via_mailbox_id) if is_alias(inbox) else None


def mailbox_used(inboxes: Iterable[OutreachInboxRecord], mailbox_id: Any, today: "date | Days") -> int:
    """Outreach from all of one mailbox's aliases today, by the CRM and by hand. The mailbox's own mail never counts here: a rep's from a main address
    isn't outreach, and an outreach inbox's counts against its own limit."""
    return sum(sum(sent_on(inbox, today)) for inbox in inboxes if mailbox_id is not None and mailbox_of(inbox) == mailbox_id)


def shared_cap(inbox: OutreachInboxRecord, inboxes: Iterable[OutreachInboxRecord], outreach: dict[str, Any], when: datetime) -> int:
    """The most the aliases of ``inbox``'s mailbox send in a day together: the per-main-mailbox limit in Settings > Outreach (spec 49.4), whether the
    mailbox is one from Connections or an outreach inbox with its own login. That inbox's own limit is separate, on top (Rakesh, 12 Nov).
    The aliases follow the inbox's state only where they need its login: while it's warming up or disconnected they send nothing. A PAUSED inbox is
    paused for its own email (bounces, a Gmail limit): its aliases still send through its Google login, each on its own state and limits (Rakesh, 24 Nov)."""
    if inbox.send_via_inbox_id is None:
        return int(outreach["alias_mailbox_cap"])
    parent = next((other for other in inboxes if other.id == inbox.send_via_inbox_id and not is_alias(other)), None)
    return int(outreach["alias_mailbox_cap"]) if parent is not None and parent.status in (INBOX_ACTIVE, INBOX_PAUSED) and when >= ready_from(parent) else 0


def room_with_mailbox(inbox: OutreachInboxRecord, inboxes: Iterable[OutreachInboxRecord], outreach: dict[str, Any], now: datetime, today: "date | Days") -> int:
    """What it can still send today: its own room, and for an alias no more than its mailbox's aliases have left together (spec 49.4). ``inboxes`` are all of the rep's, not only the aliases."""
    left = room(inbox, outreach, now, today)
    if (mailbox := mailbox_of(inbox)) is None:
        return left
    inboxes = list(inboxes)
    return min(left, shared_cap(inbox, inboxes, outreach, now) - mailbox_used(inboxes, mailbox, today))
