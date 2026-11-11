"""A card clears itself once the rep has acted on its deal (Rakesh, 11 Nov 2026: nudges go away on the rep's own activity).

Applies to every open email/invite draft and every ready document on the Deal cycle tab, for every rep, by one rule. After the card was made, any of these
on its deal settles it:

- an email from our side whose people include someone on the card's To list or a contact of the deal (mail only between teammates does not count). An email
  sent up to 24 hours BEFORE the card was made counts too when it is on the card's own thread (a late agent run);
- a call or a note logged by someone on the deal's team (AE, SDR, the card's sender), or a meeting held on it;
- a stage move made by one of them;
- the deal itself having moved into a closed, on-hold, backlog or not-a-fit stage since the card was made.

The card then has status ``resolved`` with the sentence that says why ("Ada emailed Dana on 6 Nov"), the activity, and the time. Its reminder is closed and its
bells dismissed. A resolved draft can be reopened, like one an email cleared. Ignored and snoozed cards are left alone. SQL only: no AI, nothing is sent.
Nothing here reopens a card.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import emails, set_aside, tell
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import CLOSED, DOC_READY, EMAIL, ITEM_DRAFT, OPEN_DRAFTS
from gtm.modules.deals.models import DealContactRecord, DealRecord, StageHistoryRecord
from gtm.modules.engagement.rules import email_side
from gtm.modules.meetings.repo import meetings
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.domains import addresses, is_ours
from gtm.platform.identity import UserRecord

RESOLVED = "resolved"
REASON = "rep_acted"  # the reminder's resolved_reason
LATE_RUN = timedelta(hours=24)
_a = emails.activities


@dataclass
class Found:
    card_type: str  # draft or document
    card_id: uuid.UUID
    deal_id: uuid.UUID
    rule: str  # email, call, note, meeting, stage, closed
    at: datetime
    activity_id: uuid.UUID | None
    sentence: str
    label: str


def _day(value: datetime) -> str:
    return f"{value.day} {value:%b}"


def _first(name: str | None, fallback: str = "the team") -> str:
    return (name or "").split(" ")[0] or fallback


async def _facts(session: AsyncSession, deal: DealRecord, since: datetime, team_extra: set[uuid.UUID]) -> dict[str, Any]:
    """What happened on one deal since ``since``, read once for all its cards."""
    team = {item for item in (deal.assigned_to_id, deal.sdr_id, *team_extra) if item}
    contact_ids = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal.id))).all())
    contacts = (await session.execute(select(ProspectRecord.id, ProspectRecord.email, ProspectRecord.first_name).where(ProspectRecord.id.in_(contact_ids)))).all() if contact_ids else []
    rows = (await session.execute(select(_a).where(_a.c.deal_id == deal.id, _a.c.created_at > since - LATE_RUN, _a.c.type.in_(("email", "call", "note", "meeting"))).order_by(_a.c.created_at))).all()
    held = (await session.execute(select(meetings.c.id, meetings.c.ends_at, meetings.c.title).where(meetings.c.deal_id == deal.id, meetings.c.status == "completed", meetings.c.is_internal.is_not(True), meetings.c.ends_at > since).order_by(meetings.c.ends_at))).all()
    moves = (await session.scalars(select(StageHistoryRecord).where(StageHistoryRecord.deal_id == deal.id, StageHistoryRecord.changed_at > since, StageHistoryRecord.changed_by_id.in_(team)).order_by(StageHistoryRecord.changed_at))).all() if team else []
    ids = {row.created_by_id for row in rows if row.created_by_id} | {move.changed_by_id for move in moves if move.changed_by_id} | team
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}
    return {"team": team, "contacts": contacts, "by_email": {(row.email or "").lower(): row.first_name for row in contacts if row.email}, "rows": rows, "held": held, "moves": moves, "names": names}


def _emailed(facts: dict[str, Any], card: Any, row: Any, mine: set[str]) -> str | None:
    """The sentence when this email counts for the card, else None."""
    sent_to = {address for address in (*addresses(row.email_to), *addresses(row.email_cc)) if not is_ours(address)}
    if not sent_to & (mine | set(facts["by_email"])):
        return None
    who = _first(facts["names"].get(row.created_by_id), "Someone")
    people = [facts["by_email"].get(address) for address in sorted(sent_to) if facts["by_email"].get(address)]
    target = _first(people[0]) if people else sorted(sent_to)[0]
    return f"{who} emailed {target} on {_day(row.created_at)}"


def _decide(deal: DealRecord, card: Any, facts: dict[str, Any], is_draft: bool, closed_label: Any) -> Found | None:
    """The earliest thing on the deal since the card was made that settles it, or None."""
    reopened = card.resolved_at is not None  # the rep reopened it: only what happens after that can clear it again
    made = max(card.created_at, card.resolved_at) if reopened else card.created_at
    best: Found | None = None

    def consider(rule: str, at: datetime, activity_id: uuid.UUID | None, sentence: str) -> None:
        nonlocal best
        if best is None or at < best.at:
            best = Found("draft" if is_draft else "document", card.id, deal.id, rule, at, activity_id, sentence, (card.subject if is_draft else card.title) or card.prompt_key)

    mine = {address.lower() for address in (card.to_emails or [])} if is_draft else set()
    thread = getattr(card, "thread_id", None)
    for row in facts["rows"]:
        kind = (row.type or "").lower()
        if kind == "email":
            if email_side(row) != "rep":
                continue
            on_thread = bool(thread) and isinstance(row.metadata, dict) and row.metadata.get("gmail_thread_id") == thread
            if row.created_at <= made and not (on_thread and not reopened and made - row.created_at <= LATE_RUN):
                continue
            sentence = _emailed(facts, card, row, mine)
            if sentence:
                consider("email", row.created_at, row.id, sentence)
        elif row.created_at > made and row.created_by_id in facts["team"] and (row.source or "") != "system":
            who = _first(facts["names"].get(row.created_by_id), "Someone")
            word = {"call": "logged a call", "note": "added a note", "meeting": "logged a meeting"}[kind]
            consider(kind, row.created_at, row.id, f"{who} {word} on {_day(row.created_at)}")
    for meeting in facts["held"]:
        consider("meeting", meeting.ends_at, meeting.id, f"A meeting was held on {_day(meeting.ends_at)}")
    for move in facts["moves"]:
        consider("stage", move.changed_at, move.id, f"{_first(facts['names'].get(move.changed_by_id), 'Someone')} moved the deal to {closed_label(move.to_stage)} on {_day(move.changed_at)}")
    if deal.stage in CLOSED and deal.stage_entered_at and deal.stage_entered_at > made:
        consider("closed", deal.stage_entered_at, None, f"The deal moved to {closed_label(deal.stage)} on {_day(deal.stage_entered_at)}")
    return best


async def find(session: AsyncSession, now: datetime, *, deal_id: uuid.UUID | None = None) -> list[Found]:
    """Every open card the rule settles, without writing anything."""
    from gtm.modules.deals import stages as pipeline_settings

    label = (await pipeline_settings.load(session)).label
    drafts = select(DealDraftRecord).where(DealDraftRecord.status.in_(OPEN_DRAFTS), DealDraftRecord.channel == EMAIL, set_aside.awake(DealDraftRecord, now))
    docs = select(DealDocumentRecord).where(DealDocumentRecord.status == DOC_READY, set_aside.awake(DealDocumentRecord, now))
    if deal_id is not None:
        drafts, docs = drafts.where(DealDraftRecord.deal_id == deal_id), docs.where(DealDocumentRecord.deal_id == deal_id)
    cards: dict[uuid.UUID, list[tuple[Any, bool]]] = {}
    for row in (await session.scalars(drafts)).all():
        cards.setdefault(row.deal_id, []).append((row, True))
    for row in (await session.scalars(docs)).all():
        cards.setdefault(row.deal_id, []).append((row, False))
    found: list[Found] = []
    for did, items in cards.items():
        deal = await session.get(DealRecord, did)
        if deal is None or deal.deleted_at is not None:
            continue
        extra = {row.sender_id for row, is_draft in items if is_draft and row.sender_id} | {row.owner_id for row, is_draft in items if not is_draft and row.owner_id}
        facts = await _facts(session, deal, min(row.created_at for row, _ in items), extra)
        for row, is_draft in items:
            hit = _decide(deal, row, facts, is_draft, label)
            if hit is not None:
                found.append(hit)
    return found


async def apply(session: AsyncSession, found: list[Found], now: datetime) -> int:
    """Settle each: the card is resolved with its sentence, its reminder closed and its bells dismissed. The caller commits."""
    done = 0
    for hit in found:
        model = DealDraftRecord if hit.card_type == "draft" else DealDocumentRecord
        row = await session.get(model, hit.card_id)
        if row is None or row.status not in ((*OPEN_DRAFTS,) if hit.card_type == "draft" else (DOC_READY,)):
            continue
        row.status, row.resolved_reason, row.resolved_activity_id, row.resolved_at, row.updated_at = RESOLVED, hit.sentence[:500], hit.activity_id, now, now
        reminder = await session.scalar(select(ReminderRecord).where(ReminderRecord.item_type == ITEM_DRAFT, ReminderRecord.item_id == str(row.id), ReminderRecord.resolved_at.is_(None)))
        if reminder is not None:
            reminder.resolved_at, reminder.resolved_by_activity_id, reminder.resolved_reason = now, hit.activity_id, REASON
            await tell.clear_bells(session, f"ladder:{reminder.id}:", now)
        await tell.clear_bells(session, f"pricing:{row.id}", now)
        done += 1
    return done


async def run(session: AsyncSession, now: datetime, *, deal_id: uuid.UUID | None = None) -> int:
    """The minute's pass (and the email hook's, for one deal): returns how many cards it settled."""
    done = await apply(session, await find(session, now, deal_id=deal_id), now)
    await session.commit()
    return done
