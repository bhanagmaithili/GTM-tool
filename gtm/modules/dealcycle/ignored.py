"""The ignored nudges, in the open (Rakesh, 12 Nov 2026): every Ignore keeps who, when and why, and they list at the end of Review & send, collapsed.

A rep sees the ones they ignored and can put one back; an admin sees everyone's, can filter by person, and sees how many each person has ignored (last 7 and 30 days) against
the nudges made for them, so abuse can be caught. It is information only: nothing acts on it. Each ignore and each restore also leaves a row on the deal's activity (types
the auto-clear never counts)."""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import emails, ladder
from gtm.modules.dealcycle.models import DealDocumentRecord as _doc, DealDraftRecord as _d
from gtm.modules.dealcycle.vocabulary import DOC_READY, DOC_SKIPPED, DRAFT, ITEM_DRAFT, NEEDS_PRICING, SKIPPED
from gtm.modules.deals.models import DealRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.types import UtcDatetime

SHOWN = 200
KNOWN = ("Already handled outside the CRM", "Not relevant", "Deal is dead", "Wrong owner")  # the dialog's short list; anything else is "Other"
VAGUE = 10  # an Other reason with fewer characters than this is flagged


def _top(tally: "Counter[str]", n: int = 4) -> str:
    return ", ".join(f"{why} {count}" for why, count in tally.most_common(n))


def category(reason: str) -> str:
    head = reason.split(":", 1)[0].strip()
    return head if head in KNOWN else "Other"


def is_vague(reason: str) -> bool:
    return category(reason) == "Other" and len(reason.strip()) < VAGUE
IGNORED, RESTORED = "nudge_ignored", "nudge_restored"


class IgnoredNudge(BaseModel):
    id: uuid.UUID
    kind: str  # draft or document
    deal_id: uuid.UUID
    deal: str
    title: str
    who_id: uuid.UUID | None
    who: str | None
    at: UtcDatetime
    reason: str
    can_restore: bool
    vague: bool = False  # an Other reason of only a few characters


class NudgeIgnoreSignal(BaseModel):
    """One person's ignores against the nudges made for them. Shown to admins."""

    person_id: uuid.UUID
    person: str
    last_7: int
    last_30: int
    made_30: int
    reasons: str = ""  # their most used reasons, e.g. "Not relevant 9, Other 3"


class IgnoredNudgesPage(BaseModel):
    items: list[IgnoredNudge]
    signals: list[NudgeIgnoreSignal]
    people: list[dict[str, Any]]
    top_reasons: str = ""  # everyone's most used reasons in the last 30 days (admins)


async def audit(session: AsyncSession, deal_id: uuid.UUID, kind: str, actor: Actor, text: str, now: datetime, card_id: uuid.UUID) -> None:
    await session.execute(emails.activities.insert().values(id=uuid.uuid4(), deal_id=deal_id, type=kind, source="deal_cycle", created_at=now, created_by_id=actor.user_id, content=text[:2000], metadata={"card_id": str(card_id)}))


def _title(row: Any, is_draft: bool) -> str:
    return (row.subject if is_draft else row.title) or row.prompt_key


async def _page(session: AsyncSession, actor: Actor, person: uuid.UUID | None) -> list[tuple[Any, bool, DealRecord]]:
    out: list[tuple[Any, bool, DealRecord]] = []
    for model, is_draft in ((_d, True), (_doc, False)):
        query = select(model, DealRecord).join(DealRecord, DealRecord.id == model.deal_id).where(model.ignored_at.is_not(None))
        if not actor.is_admin:
            query = query.where(model.ignored_by_id == actor.user_id)
        elif person is not None:
            query = query.where(model.ignored_by_id == person)
        out += [(row, is_draft, deal) for row, deal in (await session.execute(query.order_by(model.ignored_at.desc()).limit(SHOWN))).all()]
    return sorted(out, key=lambda item: item[0].ignored_at, reverse=True)[:SHOWN]


async def listing(session: AsyncSession, actor: Actor, person: uuid.UUID | None, now: datetime) -> IgnoredNudgesPage:
    rows = await _page(session, actor, person)
    ids = {row.ignored_by_id for row, _, _ in rows if row.ignored_by_id}
    signals: list[NudgeIgnoreSignal] = []
    used: dict[uuid.UUID, Counter[str]] = {}
    if actor.is_admin:
        since7, since30 = now - timedelta(days=7), now - timedelta(days=30)
        counts: dict[uuid.UUID, list[int]] = {}
        for model in (_d, _doc):
            for who, at, why in (await session.execute(select(model.ignored_by_id, model.ignored_at, model.ignore_reason).where(model.ignored_at >= since30, model.ignored_by_id.is_not(None)))).all():
                got = counts.setdefault(who, [0, 0, 0])
                got[1] += 1
                got[0] += at >= since7
                used.setdefault(who, Counter())[category(why or "")] += 1
        made: dict[uuid.UUID, int] = {}
        for model, column in ((_d, _d.sender_id), (_doc, _doc.owner_id)):
            for who, n in (await session.execute(select(column, func.count()).where(model.created_at >= since30, column.is_not(None)).group_by(column))).all():
                made[who] = made.get(who, 0) + n
        ids |= set(counts)
        names_for = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}
        signals = sorted((NudgeIgnoreSignal(person_id=who, person=names_for.get(who, "Former teammate"), last_7=n[0], last_30=n[1], made_30=max(made.get(who, 0), n[1]), reasons=_top(used[who])) for who, n in counts.items()), key=lambda s: -s.last_30)
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}
    overall: Counter[str] = Counter()
    for tally in used.values():
        overall.update(tally)
    items = [
        IgnoredNudge(id=row.id, kind="draft" if is_draft else "document", deal_id=deal.id, deal=deal.name, title=_title(row, is_draft), who_id=row.ignored_by_id, who=names.get(row.ignored_by_id), at=row.ignored_at, reason=row.ignore_reason or "", can_restore=row.status in (SKIPPED, DOC_SKIPPED), vague=is_vague(row.ignore_reason or ""))
        for row, is_draft, deal in rows
    ]  # fmt: skip
    return IgnoredNudgesPage(items=items, signals=signals, people=[{"id": str(who), "name": names.get(who, "Former teammate")} for who in ids] if actor.is_admin else [], top_reasons=_top(overall))


async def restore(session: AsyncSession, actor: Actor, kind: str, card_id: uuid.UUID, now: datetime) -> None:
    """Put an ignored card back open, for the person who ignored it or an admin. The ignore stays on the deal's activity."""
    is_draft = kind == "draft"
    row = await session.get(_d if is_draft else _doc, card_id)
    if row is None or row.ignored_at is None:
        raise NotFound("That ignored nudge isn't there any more.")
    if not actor.is_admin and row.ignored_by_id != actor.user_id:
        raise Forbidden("You can put back only what you ignored.")
    if row.status not in (SKIPPED, DOC_SKIPPED):
        raise Conflict("It isn't ignored any more.")
    deal = await session.get(DealRecord, row.deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    if is_draft:
        row.status = NEEDS_PRICING if row.pricing_required and not row.pricing_approved_at else DRAFT
    else:
        row.status = DOC_READY
    was = row.ignore_reason
    row.ignore_reason, row.ignored_by_id, row.ignored_at, row.updated_at = None, None, None, now
    await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
    await audit(session, row.deal_id, RESTORED, actor, f"{actor.name} put back “{_title(row, is_draft)}”, ignored earlier: {was}", now, row.id)
    await session.commit()

