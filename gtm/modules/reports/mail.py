"""Emails, counted for the rebuilt reports exactly as the classic metric dictionary counts them
(app/services/metric_definitions.py and performance_metrics.email_counts_by_rep, ported here
because gtm doesn't import the legacy app):

- A send belongs to the rep whose mailbox sent it (their address, or an alias in user_aliases),
  never to the row's creator: Instantly rows have none, and a rep's mailbox sync stores mail they
  received or were copied on under their name. A mailbox-sync copy is a send only when that rep
  sent it. A manual "Log Email" entry is a send when it logs one, and belongs to whoever logged it.
- Each message id counts once per rep; old manual rows without one count once per rep, day,
  recipient and subject.
- Instantly when the source says so or it went from a cold-outreach domain with no sign of a
  person; manual for logged emails, mailbox syncs and mail copied to Zippy.
- A reply belongs to the rep it was sent to, else the deal's owner, else the prospect's, else
  whoever the row was created by.
- Only an email that's clearly an account's counts, as on the dashboard and its lists (gtm.modules.mailboxes.privacy).
"""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import String, Text, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import DateTime

from gtm.modules.mailboxes import privacy
from gtm.modules.accounts import touch_owners
from gtm.platform import ownership, workspace
from gtm.platform.domains import is_test_prospect

SENDING_DOMAINS = frozenset({"beacon.li", "beaconli.co", "beaconli.com", "beaconai.co"})
INSTANTLY_DOMAINS = frozenset({"beaconli.co", "beaconli.com", "beaconai.co"})
MANUAL_LOG_SEND_STATUSES = frozenset({"", "sent"})
# Instantly history the migration brought in: on the timeline and in Older campaigns, in nobody's counts. Live sync holds nearly all of it.
IMPORTED_HISTORY = "instantly_history"
_ADDRESS = re.compile(r"[\w.!#$%&'*+/=?^_`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}")
# A calendar invitation's answer (Google, Outlook, iCal): it is mail from the invitee, but not a reply to anything we wrote.
CALENDAR_ANSWER = r"^\s*(accepted|declined|tentative|tentatively accepted)\s*:"
# Inbound mail that is not a person answering (Rakesh, 21 Nov): a meeting invitation or cancellation, and an automatic or out-of-office reply. By the SUBJECT only, and only at its START (after any
# Re:/Fw: prefixes for the automatic replies only, never for an invitation) followed by a colon: "Automatic reply:", "Auto-reply:", "Out of office:", "OOO:", "Invitation:", "Updated invitation:", "Canceled:". Never "contains" (an ordinary subject can hold these
# words), never the body (a real reply can quote an invitation). It applies to mail that came to us ONLY (``drop_inbound_noise``): what our reps sent keeps the old rule exactly, because sent mail is Touches.
INBOUND_NOT_AN_ANSWER = re.compile(
    # An automatic reply may be "Re:"/"Fw:" prefixed (mail systems answer a thread); an invitation or a cancellation is the mail itself, so it starts the subject directly: a person's own
    # "Re: Invitation: ..." with real words is a reply and counts.
    # "I'm out of the office ..." is a mail system's own subject and needs no colon.
    r"^\s*(?:(?:(?:(?:re|fw|fwd)\s*:\s*)*(?:automatic reply|auto[- ]?reply|autoreply|out of (?:the )?office(?: auto-?reply)?|ooo)|(?:updated )?invitation|cancell?ed(?: event)?|reminder|hold|(?:microsoft )?teams meeting)\s*:|(?:i['\u2019]m|i am) out of (?:the )?office\b|(?:appointment|meeting|booking) (?:booked|confirmed|scheduled|reminder)\b)", re.IGNORECASE,
)
_SUBJECT_PREFIX = re.compile(r"^\s*(?:re|fw|fwd)\s*:\s*", re.IGNORECASE)

_activities = table(
    "activities", column("id", UUID), column("type", String), column("medium", String), column("source", String),
    column("external_source", String), column("created_by_id", UUID), column("deal_id", UUID), column("contact_id", UUID),
    column("created_at", DateTime), column("email_message_id", String), column("email_subject", String), column("email_from", String),
    column("email_to", Text), column("email_cc", Text), column("email_bcc", Text), column("metadata", JSONB),
)  # fmt: skip
_users = table("users", column("id", UUID), column("email", String))
_aliases = table("user_aliases", column("user_id", UUID), column("email", String))
_deals = workspace.table("deals", column("id", UUID), column("assigned_to_id", UUID))
_contacts = table("contacts", column("id", UUID), column("assigned_to_id", UUID))


@dataclass
class EmailCounts:
    manual: int = 0
    instantly: int = 0
    replied: int = 0

    @property
    def sent(self) -> int:
        return self.manual + self.instantly


def _meta(row) -> dict:
    return row.meta if isinstance(row.meta, dict) else {}


def _low(value: object) -> str:
    return str(value or "").strip().lower()


def meta_of(row) -> dict:
    return _meta(row)


def sender(row) -> str:
    """The real sender, including rows stored before the raw address was kept."""
    return str(_meta(row).get("raw_email_from") or row.email_from or "").strip()


def ours(address: object) -> str | None:
    """The local part of one of our sending addresses, else None."""
    if is_test_prospect(address):
        return None
    local, _, domain = _low(address).partition("@")
    return local if local and domain and (domain in SENDING_DOMAINS or domain.startswith("beaconli.")) else None


def zippy_copied(row) -> bool:
    for value in (row.email_cc, row.email_bcc):
        for address in _low(value).split(","):
            local, _, domain = address.strip().rpartition("@")
            if domain in SENDING_DOMAINS and (local == "zippy" or local.startswith("zippy+")):
                return True
    return False


def kind(row) -> Literal["send", "open", "reply"] | None:
    if _low(row.external_source) == IMPORTED_HISTORY:
        return None
    event = _low(_meta(row).get("event_type"))
    if event == "email_opened":
        return "open"
    if event == "reply_received" or _low(row.source) == "email_reply":
        return "reply"
    if event == "manual_email_logged":
        return "send" if _low(_meta(row).get("email_status")) in MANUAL_LOG_SEND_STATUSES else None
    return "send" if event in {"email_sent", ""} else None


def bucket(row) -> Literal["manual", "instantly"] | None:
    source, external = _low(row.source), _low(row.external_source)
    if source == "instantly" or external.startswith("instantly"):
        return "instantly"
    if source == "manual":
        return "manual"
    address = _low(sender(row))
    domain = address.split("@", 1)[1] if "@" in address else ""
    if is_test_prospect(address) or (domain not in SENDING_DOMAINS and not domain.startswith("beaconli.")):
        return None
    if source in {"personal_email_sync", "gmail_sync"} or zippy_copied(row):
        return "manual"
    return "instantly" if domain in INSTANTLY_DOMAINS else None


def sender_index(users: list, aliases: list) -> dict[str, uuid.UUID]:
    """Sending address or local part → rep: a primary @beacon.li local part maps to its user on
    every one of our domains; an alias maps by full address and claims its local part if free."""
    index: dict[str, uuid.UUID] = {}
    for user in users:
        email = _low(user.email)
        if email.endswith("@beacon.li"):
            index[email.split("@")[0]] = user.id
    for alias in aliases:
        email = _low(alias.email)
        local, _, domain = email.partition("@")
        if local and domain in SENDING_DOMAINS:
            index[email] = alias.user_id
            index.setdefault(local, alias.user_id)
    return index


def _rep_of(address: object, index: dict[str, uuid.UUID]) -> uuid.UUID | None:
    local = ours(address)
    return (index.get(_low(address)) or index.get(local)) if local else None


def _syncing_user(row) -> uuid.UUID | None:
    if row.created_by_id:
        return row.created_by_id
    try:
        raw = _meta(row).get("synced_by_user_id")
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


def send_rep(row, index: dict[str, uuid.UUID]) -> uuid.UUID | None:
    if _low(row.source) == "manual":
        return row.created_by_id
    rep = _rep_of(sender(row), index)
    return None if _low(row.source) == "personal_email_sync" and rep != _syncing_user(row) else rep


def is_send(row, index: dict[str, uuid.UUID]) -> bool:
    if kind(row) != "send" or bucket(row) is None:
        return False
    return send_rep(row, index) is not None if _low(row.source) == "personal_email_sync" else True


def reply_rep(row, index: dict[str, uuid.UUID]) -> uuid.UUID | None:
    for value in (row.email_to, row.email_cc):
        for address in str(value or "").split(","):
            local = ours(address)
            if local and local in index:
                return index[local]
    return _rep_of(sender(row), index)


def _subject(value: object) -> str:
    subject = _low(value)
    while (stripped := _SUBJECT_PREFIX.sub("", subject, count=1).strip()) != subject:
        subject = stripped
    return " ".join(subject.split())


def _manual_key(row, rep: str) -> tuple | None:
    if bucket(row) != "manual" or str(row.email_message_id or "").strip() or not row.created_at:
        return None
    to = sorted({m.group(0).lower() for m in _ADDRESS.finditer(str(row.email_to or ""))})
    recipient = f"contact:{row.contact_id}" if row.contact_id else (f"to:{','.join(to)}" if to else None)
    return (rep, row.created_at.date(), recipient, _subject(row.email_subject) or "<blank-subject>") if recipient else None


def first_time(row, rep: uuid.UUID | None, seen_ids: dict[str, set[str]], seen_manual: set[tuple]) -> bool:
    """Whether this send is new for this rep: one message id once, and old manual rows once per day, recipient and subject."""
    message = str(row.email_message_id or "").strip()
    if message:
        if message in seen_ids[str(rep)]:
            return False
        seen_ids[str(rep)].add(message)
    manual_key = _manual_key(row, str(rep))
    if manual_key:
        if manual_key in seen_manual:
            return False
        seen_manual.add(manual_key)
    return True


def received(row) -> bool:
    """Mail a rep's inbox sync or Zippy stored from someone outside us. It has no event, so nothing else marks it as an answer."""
    address = sender(row)
    return _low(row.source) in {"personal_email_sync", "gmail_sync"} and bool(address) and ours(address) is None and not is_test_prospect(address)


async def load_rows(session: AsyncSession, start: datetime, end: datetime, outreach_only: bool = True, contact_ids: set[uuid.UUID] | None = None) -> list:
    """Every email row in [start, end), naive UTC, oldest first, with just the event keys these rules read.

    ``outreach_only`` (the default) leaves out what is not outreach to a prospect: mail with people at a customer or at an account where a deal is being worked, and calendar answers
    (Accepted:, Declined:, Tentative: from an iCal invitation, which are not replies). False is the rule the pay gate used before 20 Nov (``plan.activity``).
    """
    from gtm.modules.accounts import lifecycle  # here: lifecycle imports modules that import this one

    a = _activities

    def meta(name: str):
        return func.jsonb_extract_path_text(a.c.metadata, name)

    slim = func.jsonb_build_object("event_type", meta("event_type"), "raw_email_from", meta("raw_email_from"),
                                   "synced_by_user_id", meta("synced_by_user_id"), "email_status", meta("email_status"),
                                   "reply_tone", meta("reply_tone"), "reply_tone_confidence", meta("reply_tone_confidence"), type_=JSONB)  # fmt: skip
    found = list((await session.execute(
        select(*[c for c in a.c if c.name != "metadata"], slim.label("meta"))
        .where(or_(func.lower(a.c.type) == "email", func.lower(a.c.medium) == "email"),
               func.coalesce(a.c.external_source, "") != IMPORTED_HISTORY,
               # The classic dashboard's rule too: an email counts only when it's clearly an account's (gtm.modules.mailboxes.privacy).
               privacy.emails_seen(a, privacy.NOBODY),
               or_(a.c.source == "email_reply", func.coalesce(meta("event_type"), "email_sent").in_(("email_sent", "reply_received", "manual_email_logged"))),
               and_(a.c.created_at >= start, a.c.created_at < end), *([a.c.contact_id.in_(contact_ids)] if contact_ids is not None else []),
               # Mail with people at an account whose deal is being worked right now, or that is already a customer, is correspondence, not outreach (Rakesh, 20 Nov): it counts as neither sent nor a reply, anywhere that reads these rows.
               *([lifecycle.not_outreach_off(a.c.contact_id, a.c.deal_id, a.c.created_at), func.coalesce(a.c.email_subject.op("!~*")(CALENDAR_ANSWER), True)] if outreach_only else []),
               *([lifecycle.not_outreach_deal(a.c.deal_id)] if outreach_only else []))
        .order_by(a.c.created_at)
    )).all())  # fmt: skip
    return await drop_inbound_noise(session, found) if outreach_only else found


async def drop_inbound_noise(session: AsyncSession, rows: list) -> list:
    """Leaves out the mail that came to us and is an invitation or an automatic reply by its subject; every email one of our people sent stays, whatever its subject."""
    if not any(INBOUND_NOT_AN_ANSWER.match(row.email_subject or "") for row in rows):
        return rows
    index = await index_of(session)
    return [row for row in rows if not (INBOUND_NOT_AN_ANSWER.match(row.email_subject or "") and not is_send(row, index))]


async def index_of(session: AsyncSession) -> dict[str, uuid.UUID]:
    return sender_index((await session.execute(select(_users))).all(), (await session.execute(select(_aliases))).all())


def counted_sends(rows: list, index: dict[str, uuid.UUID], owners: ownership.TouchOwners | None = None) -> Iterator[tuple[uuid.UUID | None, object, Literal["manual", "instantly"]]]:
    """(rep, row, bucket) for every send ``counts`` counts, oldest first: a rep's sent total is how many of these are theirs.
    Key None is a send from our domains that no user is mapped to, or on an account nobody owns. With ``owners`` a send counts
    only for an owner of its account as it is now; one on someone else's account is left out."""
    seen_ids: dict[str, set[str]] = defaultdict(set)
    seen_manual: set[tuple] = set()
    for row in rows:
        if kind(row) == "send" and is_send(row, index):
            rep = send_rep(row, index)
            if not first_time(row, rep, seen_ids, seen_manual):
                continue
            which = bucket(row)
            if which:
                if owners is not None:
                    credit = owners.credit(rep, row.contact_id, row.deal_id)
                    if not credit.counts:
                        continue
                    rep = credit.rep
                yield rep, row, which


async def counts(session: AsyncSession, start: datetime, end: datetime, outreach_only: bool = True) -> dict[uuid.UUID | None, EmailCounts]:
    """Sends (manual and Instantly) and replies per rep in [start, end), naive UTC. Key None holds
    sends from our domains that no user is mapped to."""
    rows = await load_rows(session, start, end, outreach_only)
    if not rows:
        return {}
    index = await index_of(session)
    owners = await touch_owners.touch_owners(session)
    replies = [row for row in rows if kind(row) == "reply"]
    deal_ids = {row.deal_id for row in replies if row.deal_id}
    contact_ids = {row.contact_id for row in replies if row.contact_id}
    deal_owner = dict((await session.execute(select(_deals).where(_deals.c.id.in_(deal_ids)))).all()) if deal_ids else {}
    contact_owner = dict((await session.execute(select(_contacts).where(_contacts.c.id.in_(contact_ids)))).all()) if contact_ids else {}

    out: dict[uuid.UUID | None, EmailCounts] = defaultdict(EmailCounts)
    for rep, row, which in counted_sends(rows, index, owners):
        setattr(out[rep], which, getattr(out[rep], which) + 1)
    for row in rows:
        if kind(row) == "reply":
            rep = reply_rep(row, index) or deal_owner.get(row.deal_id) or contact_owner.get(row.contact_id) or row.created_by_id
            credit = owners.credit(rep, row.contact_id, row.deal_id)
            if credit.counts:
                out[credit.rep].replied += 1
    return dict(out)
