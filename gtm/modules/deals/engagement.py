"""Who last moved a deal forward: the seller's and the buyer's latest touch.

A port of the legacy board's engagement signals (``app/repositories/deal.py``),
held to it by parity tests. Activities reach a deal directly or through its
stakeholders (reps log calls against the person, not the deal). Bulk senders
and system bookkeeping never count as engagement.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, bindparam, column, select, table, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.engagement_text import infer_reason, signal_label
from gtm.modules.deals.models import DealContactRecord
from gtm.platform.config import get_settings

ENGAGEMENT_TYPES = ("call", "email", "linkedin", "whatsapp", "meeting", "transcript", "note", "comment")
SIGNAL_ROWS = 6

_activities = table(
    "activities",
    column("id", UUID), column("deal_id", UUID), column("contact_id", UUID), column("created_at"),
    column("type", String), column("source", String), column("email_from", String), column("email_subject", String),
    column("content", Text), column("ai_summary", Text), column("metadata", JSONB),
)  # fmt: skip

_NOISE_LOCAL = {
    "noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "bounce", "notification",
    "notifications", "newsletter", "marketing", "campaign", "broadcast", "register", "registration", "reservations",
    "events", "event", "updates", "news", "billing", "invoice", "receipts", "accounts", "techcomms", "unsubscribe",
    "alerts",
}  # fmt: skip
_NOISE_SUBDOMAINS = {
    "email", "emails", "mail", "mailer", "mailing", "e", "em", "send", "sending", "sender", "smtp", "mg", "sg",
    "news", "newsletter", "marketing", "mkt", "campaign", "campaigns", "reply", "replies", "bounce", "bounces",
    "notify", "notification", "notifications", "click", "clicks", "link", "links", "list", "lists", "cmail",
    "ccsend", "events",
}  # fmt: skip


def is_bulk_sender(address: str | None) -> bool:
    """A bulk, automated or marketing sender: never a real buyer or rep touch."""
    address = (address or "").strip().lower()
    if "@" not in address:
        return False
    local, _, domain = address.partition("@")
    if local in _NOISE_LOCAL or any(m in local for m in ("noreply", "no-reply", "donotreply", "mailer-daemon", "newsletter")):
        return True
    labels = [part for part in domain.split(".") if part]
    if len(labels) >= 3:
        head = labels[0]
        return head in _NOISE_SUBDOMAINS or bool(re.fullmatch(r"(e|em|t|tp|mg|sg|p|cm|mta)\d+", head))
    return False


def _domain(address: str | None) -> str:
    address = (address or "").strip().lower()
    return address.split("@", 1)[1] if "@" in address else ""


def is_internal(address: str | None) -> bool:
    domain = _domain(address)
    return bool(domain and domain in {"beacon.li", _domain(get_settings().gmail_shared_inbox)})


@dataclass
class Touch:
    id: uuid.UUID
    created_at: datetime
    type: str | None
    source: str | None
    email_from: str | None
    contact_id: uuid.UUID | None
    email_subject: str | None = None
    content: str | None = None
    ai_summary: str | None = None
    metadata: Any = None


def is_seller_touch(row: Touch) -> bool:
    if row.type == "email":
        return is_internal(row.email_from) and not is_bulk_sender(row.email_from)
    return row.type in {"call", "meeting", "transcript", "note"} or row.source in {"aircall", "tldv", "google_calendar"}


def is_client_touch(row: Touch, *, via_stakeholder: bool = False) -> bool:
    if row.type == "email":
        return bool(row.email_from) and not is_internal(row.email_from) and not is_bulk_sender(row.email_from)
    # A rep's own logged call is outbound work, not the buyer engaging.
    if row.type == "call" and (row.source or "").strip().lower() == "manual":
        return False
    if via_stakeholder:
        return row.type in {"call", "meeting", "transcript"}
    return bool(row.contact_id) or row.type in {"call", "meeting", "transcript"}


@dataclass
class Engagement:
    at: datetime
    signal: dict[str, Any]
    reason: str | None = None


@dataclass
class DealEngagement:
    seller: Engagement | None = None
    client: Engagement | None = None
    rows: dict[str, list[Touch]] = field(default_factory=dict)


async def load(session: AsyncSession, deal_ids: list[uuid.UUID]) -> dict[uuid.UUID, DealEngagement]:
    """Latest seller and client touch per deal, with what happened and why it matters."""
    if not deal_ids:
        return {}
    a = _activities
    lite = (a.c.id, a.c.created_at, a.c.type, a.c.source, a.c.email_from, a.c.contact_id)
    direct = (await session.execute(select(a.c.deal_id, *lite).where(a.c.deal_id.in_(deal_ids)))).all()
    via = (
        await session.execute(
            select(DealContactRecord.deal_id, *lite)
            .join(a, a.c.contact_id == DealContactRecord.contact_id)
            .where(DealContactRecord.deal_id.in_(deal_ids), a.c.type.in_(ENGAGEMENT_TYPES))
        )
    ).all()

    sides: dict[uuid.UUID, dict[str, list[Touch]]] = {}
    by_id: dict[uuid.UUID, list[Touch]] = {}
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for row, via_stakeholder in [(row, False) for row in direct] + [(row, True) for row in via]:
        if not row.deal_id or (row.deal_id, row.id) in seen:
            continue
        seen.add((row.deal_id, row.id))
        touch = Touch(row.id, row.created_at, row.type, row.source, row.email_from, row.contact_id)
        seller, client = is_seller_touch(touch), is_client_touch(touch, via_stakeholder=via_stakeholder)
        buckets = sides.setdefault(row.deal_id, {"seller": [], "client": []})
        if seller:
            buckets["seller"].append(touch)
        if client:
            buckets["client"].append(touch)
        if seller or client:
            by_id.setdefault(row.id, []).append(touch)

    for buckets in sides.values():
        for rows in buckets.values():
            rows.sort(key=lambda touch: touch.created_at, reverse=True)
            del rows[SIGNAL_ROWS:]
    needed = {touch.id for buckets in sides.values() for rows in buckets.values() for touch in rows}
    if needed:
        heavy = select(a.c.id, a.c.email_subject, a.c.content, a.c.ai_summary, a.c.metadata).where(a.c.id.in_(needed))
        for row in (await session.execute(heavy)).all():
            for touch in by_id.get(row.id, ()):
                touch.email_subject, touch.content, touch.ai_summary, touch.metadata = (
                    row.email_subject, row.content, row.ai_summary, row.metadata,
                )  # fmt: skip

    out: dict[uuid.UUID, DealEngagement] = {}
    for deal_id, buckets in sides.items():
        result = DealEngagement(rows=buckets)
        for side in ("seller", "client"):
            rows = buckets[side]
            if not rows:
                continue
            signal = signal_label(rows[0])
            reason = infer_reason(rows, side=side)
            if reason:
                signal["reason"] = reason
            setattr(result, side, Engagement(rows[0].created_at, signal, reason))
        out[deal_id] = result
    return out


# The board's signals per deal, kept beside a fingerprint of the touch rows they were read from. The board reloads
# for every open tab on each deal edit, and reading every touch of every live deal costs about a second of the API's
# CPU, so only deals whose touches changed are read again. Each API process keeps its own.
_SIGNALS: dict[uuid.UUID, tuple[tuple[int, int], DealEngagement]] = {}
_NO_TOUCHES = (0, 0)
# How many touch rows feed a deal's signals, and the sum of their row versions (xmin): any touch added, edited, moved
# or deleted, and any stakeholder with touches joining or leaving, changes one or the other. The same two sets load reads.
_FINGERPRINTS = text("""
    SELECT deal_id, count(*) AS n, coalesce(sum(v), 0) AS v FROM (
        SELECT a.deal_id, a.xmin::text::bigint AS v FROM activities a WHERE a.deal_id = ANY(:ids)
        UNION ALL
        SELECT dc.deal_id, a.xmin::text::bigint FROM deal_contacts dc JOIN activities a ON a.contact_id = dc.contact_id
        WHERE dc.deal_id = ANY(:ids) AND a.type = ANY(:types)
    ) touches GROUP BY deal_id
""").bindparams(bindparam("ids", type_=ARRAY(UUID(as_uuid=True))), bindparam("types", type_=ARRAY(String)))


async def fingerprints(session: AsyncSession, deal_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    rows = await session.execute(_FINGERPRINTS, {"ids": deal_ids, "types": list(ENGAGEMENT_TYPES)})
    return {row.deal_id: (int(row.n), int(row.v)) for row in rows}


async def signals(session: AsyncSession, deal_ids: list[uuid.UUID]) -> dict[uuid.UUID, DealEngagement]:
    """The seller's and client's latest touch per deal, as load gives them, reading again only deals whose touches changed."""
    if not deal_ids:
        return {}
    prints = await fingerprints(session, deal_ids)
    stale = [deal_id for deal_id in deal_ids if (kept := _SIGNALS.get(deal_id)) is None or kept[0] != prints.get(deal_id, _NO_TOUCHES)]
    if stale:
        fresh = await load(session, stale)
        for deal_id in stale:
            found = fresh.get(deal_id)
            _SIGNALS[deal_id] = (prints.get(deal_id, _NO_TOUCHES), DealEngagement(seller=found.seller, client=found.client) if found else DealEngagement())
    return {deal_id: _SIGNALS[deal_id][1] for deal_id in deal_ids}
