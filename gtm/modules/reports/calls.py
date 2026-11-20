"""Calls, counted one way for every rebuilt report.

- One call per Aircall call id (its rows are one call); a call logged by hand is one call.
- Credited to whoever made it: the rep who logged it, else the Aircall agent by name, else (old
  Aircall rows with no agent) the deal's owner, then the prospect's.
- Classified by the disposition the rep picked, read from the stored value and its flags in
  Settings → Fields & options, so renaming a disposition changes nothing. Calls logged before
  dispositions were stored are read from their label, then from the call outcome, then from the
  duration (a minute or more counts as connected), as the classic rule did.
- Connected means the rep spoke to someone, callbacks included. Outcomes don't overlap: a call
  is connected, a voicemail, no answer, or unknown, so the columns add up to the calls.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Integer, String, Text, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import DateTime

from gtm.modules.prospects import vocabulary as _prospect_vocabulary  # noqa: F401  (registers the dispositions)
from gtm.modules.accounts import touch_owners
from gtm.platform import ownership, picklists
from gtm.platform.identity import UserRecord
from gtm.platform import workspace

CONNECTED_OUTCOMES = frozenset({"connected", "answered", "completed", "success", "callback"})
NOT_CONNECTED_OUTCOMES = frozenset({"missed", "no_answer", "not_answered", "voicemail", "left_voicemail", "failed", "busy", "attempted"})
VOICEMAIL_OUTCOMES = frozenset({"voicemail", "left_voicemail"})
MIN_CONNECTED_SECONDS = 60

_activities = table(
    "activities", column("id", UUID), column("call_id", String), column("type", String), column("medium", String), column("source", String),
    column("content", Text), column("call_outcome", String), column("call_duration", Integer), column("aircall_user_name", String),
    column("created_by_id", UUID), column("contact_id", UUID), column("deal_id", UUID), column("metadata", JSONB), column("created_at", DateTime),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("assigned_to_id", UUID))
_contacts = table("contacts", column("id", UUID), column("assigned_to_id", UUID))


@dataclass
class Call:
    key: str
    rep_id: uuid.UUID | None
    at: datetime
    contact_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    disposition: str | None
    connected: bool
    callback: bool
    voicemail: bool
    booked: bool
    known: bool
    # Why it is (or is not) this rep's, and who owns the account now: the current-owner rule (ownership.touch_owners).
    why: str = ""
    account_owner: str = ""
    done_by: uuid.UUID | None = None  # who made it, before the owner rule decided whose number it is

    @property
    def outcome(self) -> str:
        if self.connected:
            return "connected"
        if self.voicemail:
            return "voicemail"
        return "no_answer" if self.known else "unknown"


@dataclass(frozen=True)
class Dispositions:
    flags: dict[str, dict[str, bool]]
    labels: list[tuple[str, str]]  # (lowercased label, value), longest first

    def of(self, metadata: object, content: str | None) -> str | None:
        stored = metadata.get("call_disposition") if isinstance(metadata, dict) else None
        if isinstance(stored, str) and stored in self.flags:
            return stored
        text = (content or "").strip().lower()
        return next((value for label, value in self.labels if text.startswith(label)), None)


async def dispositions(session: AsyncSession) -> Dispositions:
    options = await picklists.options(session, "prospect", "call_disposition")
    defaults = picklists.defaults("prospect", "call_disposition")
    labels = {(o.label.strip().lower(), o.value) for o in [*options, *defaults] if o.label}
    return Dispositions(flags={o.value: dict(o.flags) for o in options}, labels=sorted(labels, key=lambda pair: -len(pair[0])))


def _norm(value: str | None) -> str:
    return (value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _agent(agent: str, users: dict[str, uuid.UUID]) -> uuid.UUID | None:
    """The user an Aircall agent name belongs to: an exact name, else the longest name either contains."""
    if agent in users:
        return users[agent]
    matches = sorted((name for name in users if agent in name or name in agent), key=len, reverse=True)
    return users[matches[0]] if matches else None


def classify(rows: list, kinds: Dispositions) -> tuple[str | None, bool, bool, bool, bool, bool]:
    """(disposition, connected, callback, voicemail, booked, known) for one call's rows."""
    disposition = next((d for row in reversed(rows) if (d := kinds.of(row.metadata, row.content))), None)
    flags = kinds.flags.get(disposition or "", {})
    outcomes = [_norm(row.call_outcome) for row in rows if row.call_outcome]
    longest = max((row.call_duration or 0 for row in rows), default=0)
    if disposition:
        connected = bool(flags.get("spoke") or flags.get("callback"))
    elif any(o in CONNECTED_OUTCOMES for o in outcomes):
        connected = True
    elif outcomes and all(o in NOT_CONNECTED_OUTCOMES for o in outcomes):
        connected = False
    else:
        connected = longest >= MIN_CONNECTED_SECONDS
    callback = bool(flags.get("callback")) or "callback" in outcomes
    voicemail = not connected and any(o in VOICEMAIL_OUTCOMES for o in outcomes)
    booked = bool(flags.get("books_meeting")) or any(o in ("demo_scheduled_booked", "meeting_confirmed") for o in outcomes)
    known = bool(disposition or outcomes or longest)
    return disposition, connected, callback, voicemail, booked, known


async def load(session: AsyncSession, start: datetime, end: datetime, owners: ownership.TouchOwners | None = None, outreach_only: bool = True) -> list[Call]:
    """Every call made in [start, end) (naive UTC), one per call, credited and classified. A call counts only for an owner of its
    account as it is now (Unassigned: rep None); a call on someone else's account counts for nobody and is left out."""
    from gtm.modules.accounts import lifecycle  # here: lifecycle imports modules that import this one

    a = _activities
    rows = (await session.execute(
        select(a, _deals.c.assigned_to_id.label("deal_owner"), _contacts.c.assigned_to_id.label("contact_owner"))
        .select_from(a.outerjoin(_deals, _deals.c.id == a.c.deal_id).outerjoin(_contacts, _contacts.c.id == a.c.contact_id))
        .where(or_(a.c.type.ilike("call"), a.c.medium.ilike("call")), a.c.created_at >= start, a.c.created_at < end, *([lifecycle.not_outreach_off(a.c.contact_id, a.c.deal_id, a.c.created_at)] if outreach_only else []))
        .order_by(a.c.created_at)
    )).all()  # fmt: skip
    if not rows:
        return []
    kinds = await dispositions(session)
    owners = owners or await touch_owners.touch_owners(session)
    users = {(u.name or "").strip().lower(): u.id for u in (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all() if u.name}
    grouped: dict[str, list] = defaultdict(list)
    for row in rows:
        grouped[f"aircall:{row.call_id}" if row.call_id else str(row.id)].append(row)
    calls = []
    for key, group in grouped.items():
        kept = next((row for row in reversed(group) if row.call_outcome), group[-1])
        rep = next((row.created_by_id for row in group if row.created_by_id), None)
        agent = next((name for row in group if (name := (row.aircall_user_name or "").strip().lower())), "")
        if rep is None and agent:
            rep = _agent(agent, users)  # an agent who isn't on the team isn't credited to the owner
        elif rep is None:
            rep = kept.deal_owner or kept.contact_owner
        credit = owners.credit(rep, kept.contact_id, kept.deal_id)
        if not credit.counts:
            continue
        disposition, connected, callback, voicemail, booked, known = classify(group, kinds)
        calls.append(Call(key=key, rep_id=credit.rep, done_by=rep, why=credit.why, account_owner=credit.account_owner, at=kept.created_at, contact_id=kept.contact_id, deal_id=kept.deal_id, disposition=disposition,
                          connected=connected, callback=callback, voicemail=voicemail, booked=booked, known=known))  # fmt: skip
    return calls
