"""A card clears itself once the rep has acted on its deal (Rakesh, 11 Nov 2026: nudges go away on the rep's own activity).

Applies to every open email/invite draft and every ready document on the Deal cycle tab, for every rep, by one rule. After the card was made, any of these
on its deal settles it:

- an email from our side to someone on the card's To list or a contact of the deal (mail only between teammates does not count). An email to the card's own
  recipient in the 24 hours BEFORE the card was made counts too (a late agent run), unless they wrote back in between (then the draft is a reply and stays).
  An older one does not: a card made days after it is a fresh nudge;
- a call or a note logged by someone on the deal's team (AE, SDR, the card's sender), or a meeting that team owns, held on it. Someone outside the team acting
  never clears a card: it is listed in the sweep as "other_person_acted" for a person to judge. A completed task alone does not clear either;
- a stage move, or a change to the next step, a date or the amount, made by one of them;
- the deal itself having moved into a closed, on-hold, backlog or not-a-fit stage since the card was made.

The card then has status ``resolved`` with the sentence that says why ("Ada emailed Dana on 6 Nov"), the activity, and the time. Its reminder is closed and its
bells dismissed. A resolved draft can be reopened, like one an email cleared. Ignored and snoozed cards are left alone. SQL only: no AI, nothing is sent.
Nothing here reopens a card.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import emails, set_aside, store, tell
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.dealcycle.vocabulary import CLOSED, DOC_READY, EMAIL, ITEM_DRAFT, OPEN_DRAFTS
from gtm.modules.deals.models import DealContactRecord, DealRecord, StageHistoryRecord
from gtm.modules.engagement.rules import email_side
from gtm.modules.meetings.repo import meetings
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.domains import addresses, is_ours
from gtm.platform.identity import UserRecord

RESOLVED = "resolved"
REASON = "rep_acted"  # the reminder's resolved_reason
BEFORE = timedelta(hours=24)  # an email to the card's own recipient up to this long before the card was made already did its job (a late agent run); older is a fresh nudge
OTHER = "other_person_acted"  # someone outside the deal's team acted: shown in the sweep list for a person to judge, never clears by itself
# Of an edit on the deal, only these count as the rep working it (a completed task or any other edit does not).
_WORKED_FIELD = re.compile(r"next step|close date|closing date|expected close|amount|\bstage\b", re.IGNORECASE)
# Mail the rep's inbox filed that is a notice, not the rep writing to someone: a Gmail emoji reaction ("X reacted via Gmail"), calendar replies, out of office, bounces, recorder notices.
_NOTICE_TEXT = re.compile(r"\breacted (?:to your message )?via gmail\b|\bhas (?:accepted|declined|tentatively accepted) this invitation\b|\bautomatic reply\b|\bdelivery status notification\b", re.IGNORECASE)
_NOTICE_SUBJECT = ("accepted:", "declined:", "tentatively accepted:", "canceled:", "cancelled:", "invitation:", "updated invitation:", "automatic reply:", "out of office", "undeliverable:", "delivery status notification", "failure notice", "reacted via gmail", "meeting notes", "notes:", "we couldn't record your meeting", "we could not record your meeting", "unable to record", "your action items from")
NOT_ACCEPTED_KEY = "deal.followup_not_accepted"  # the day-before nudge that exists to get the invite accepted; the other follow-up (accepted) and every document do not clear on an acceptance
_a = emails.activities


def _notice(row: Any) -> bool:
    """An auto-notification filed as activity (a reaction, an invite reply, an out of office), never the rep doing the work."""
    subject = re.sub(r"^(re|fw|fwd):\s*", "", (getattr(row, "email_subject", None) or "").strip().lower())
    return any(marker in subject for marker in _NOTICE_SUBJECT) or bool(_NOTICE_TEXT.search((row.content or "")[:300]))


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
    flag_only: bool = False


def _day(value: datetime) -> str:
    return f"{value.day} {value:%b}"


def _first(name: str | None, fallback: str = "the team") -> str:
    return (name or "").split(" ")[0] or fallback


async def _facts(session: AsyncSession, deal: DealRecord, since: datetime, team_extra: set[uuid.UUID]) -> dict[str, Any]:
    """What happened on one deal since ``since``, read once for all its cards."""
    team = {item for item in (deal.assigned_to_id, deal.sdr_id, *team_extra) if item}
    contact_ids = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal.id))).all())
    contacts = (await session.execute(select(ProspectRecord.id, ProspectRecord.email, ProspectRecord.first_name).where(ProspectRecord.id.in_(contact_ids)))).all() if contact_ids else []
    rows = (await session.execute(select(_a).where(_a.c.deal_id == deal.id, _a.c.created_at > since - BEFORE, _a.c.type.in_(("email", "call", "note", "meeting", "field_change"))).order_by(_a.c.created_at))).all()
    held = (await session.execute(select(meetings.c.id, meetings.c.ends_at, meetings.c.title, meetings.c.owner_user_id).where(meetings.c.deal_id == deal.id, meetings.c.status == "completed", meetings.c.is_internal.is_not(True), meetings.c.ends_at > since).order_by(meetings.c.ends_at))).all()
    moves = (await session.scalars(select(StageHistoryRecord).where(StageHistoryRecord.deal_id == deal.id, StageHistoryRecord.changed_at > since, StageHistoryRecord.changed_by_id.in_(team)).order_by(StageHistoryRecord.changed_at))).all() if team else []
    invites = {row.id: row for row in (await session.execute(select(meetings.c.id, meetings.c.attendees, meetings.c.status, meetings.c.updated_at).where(meetings.c.deal_id == deal.id))).all()}
    ids = {row.created_by_id for row in rows if row.created_by_id} | {move.changed_by_id for move in moves if move.changed_by_id} | team
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}
    return {"team": team, "contacts": contacts, "by_email": {(row.email or "").lower(): row.first_name for row in contacts if row.email}, "rows": rows, "held": held, "moves": moves, "names": names, "invites": invites}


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
    """The earliest thing on the deal since the card was made that settles it, or None. Failing that, the first thing someone outside the team did, flagged."""
    reopened = card.resolved_at is not None  # the rep reopened it: only what happens after that can clear it again
    made = max(card.created_at, card.resolved_at) if reopened else card.created_at
    best: Found | None = None
    other: Found | None = None

    def build(rule: str, at: datetime, activity_id: uuid.UUID | None, sentence: str, flag_only: bool = False) -> Found:
        return Found("draft" if is_draft else "document", card.id, deal.id, rule, at, activity_id, sentence, (card.subject if is_draft else card.title) or card.prompt_key, flag_only)

    def consider(rule: str, at: datetime, activity_id: uuid.UUID | None, sentence: str) -> None:
        nonlocal best
        if best is None or at < best.at:
            best = build(rule, at, activity_id, sentence)

    def noted(at: datetime, activity_id: uuid.UUID | None, sentence: str) -> None:
        nonlocal other
        if other is None or at < other.at:
            other = build(OTHER, at, activity_id, sentence, True)

    mine = {address.lower() for address in (card.to_emails or [])} if is_draft else set()
    nudge = is_draft and card.prompt_key == NOT_ACCEPTED_KEY and card.meeting_id is not None  # asks them to accept the invite
    invite = facts["invites"].get(card.meeting_id) if nudge else None
    if invite is not None and (invite.status or "") != "cancelled" and invite.updated_at is not None and invite.updated_at > made:
        for person in invite.attendees if isinstance(invite.attendees, list) else []:
            if isinstance(person, dict) and person.get("response") == "accepted" and person.get("email") and not is_ours(str(person["email"])):
                consider("invite", invite.updated_at, None, f"Invite accepted by {_first(person.get('name'), 'the prospect')} on {_day(invite.updated_at)}")
                break
    rows = facts["rows"]
    for row in rows:
        kind = (row.type or "").lower()
        who = _first(facts["names"].get(row.created_by_id), "Someone")
        if kind == "email" and nudge and (row.email_subject or "").strip().lower().startswith("accepted:") and row.created_at > made and not is_ours(row.email_from or "") and (row.email_from or "").strip():
            consider("invite", row.created_at, row.id, f"Invite accepted by {facts['by_email'].get(next(iter(addresses(row.email_from)), ''), None) or 'the prospect'} on {_day(row.created_at)}")
            continue
        if kind == "email":
            if email_side(row) != "rep" or _notice(row):
                continue
            if row.created_at > made:
                sentence = _emailed(facts, card, row, mine)  # to someone on the card, or a contact of the deal
            elif not reopened and made - row.created_at <= BEFORE and not any(item.created_at > row.created_at and item.created_at < made and (item.type or "").lower() == "email" and email_side(item) == "client" for item in rows):
                # Sent to the card's own recipient in the day before it was made, and they have not written back since: the draft is the same job, already done.
                sentence = _emailed(facts, card, row, mine) if {address for address in addresses(row.email_to) if not is_ours(address)} & mine else None
            else:
                sentence = None
            if sentence:
                consider("email", row.created_at, row.id, sentence)
        elif row.created_at > made and kind in ("call", "note", "meeting"):
            if (row.source or "") == "system" or _notice(row):
                continue
            word = {"call": "logged a call", "note": "added a note", "meeting": "logged a meeting"}[kind]
            if row.created_by_id in facts["team"]:
                consider(kind, row.created_at, row.id, f"{who} {word} on {_day(row.created_at)}")
            elif row.created_by_id:
                noted(row.created_at, row.id, f"{who} (not on the deal's team) {word} on {_day(row.created_at)}")
        elif row.created_at > made and kind == "field_change" and row.created_by_id in facts["team"] and _WORKED_FIELD.search(row.content or ""):
            consider("field", row.created_at, row.id, f"{who} updated the deal on {_day(row.created_at)}")
    for meeting in facts["held"]:
        if meeting.ends_at <= made:
            continue
        if meeting.owner_user_id in facts["team"]:
            consider("meeting", meeting.ends_at, meeting.id, f"A meeting was held on {_day(meeting.ends_at)}")
        else:
            noted(meeting.ends_at, meeting.id, f"A meeting not owned by the deal's team was held on {_day(meeting.ends_at)}")
    for move in facts["moves"]:
        if move.changed_at > made:
            consider("stage", move.changed_at, move.id, f"{_first(facts['names'].get(move.changed_by_id), 'Someone')} moved the deal to {closed_label(move.to_stage)} on {_day(move.changed_at)}")
    if deal.stage in facts.get("shut", CLOSED) and deal.stage_entered_at and deal.stage_entered_at > made:
        consider("closed", deal.stage_entered_at, None, f"The deal moved to {closed_label(deal.stage)} on {_day(deal.stage_entered_at)}")
    return best or other


async def find(session: AsyncSession, now: datetime, *, deal_id: uuid.UUID | None = None) -> list[Found]:
    """Every open card the rule settles, without writing anything."""
    from gtm.modules.deals import stages as pipeline_settings

    label = (await pipeline_settings.load(session)).label
    shut = await closed_stages(session)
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
        facts["shut"] = shut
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
        if hit.flag_only:
            continue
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


async def enabled(session: AsyncSession) -> bool:
    """An admin turns this on (Settings > Notifications), after seeing the sweep's list. Until then the live passes do nothing; the tool's dry run does not need it."""
    return bool((await store.settings_of(session)).clear_on_activity)


async def run(session: AsyncSession, now: datetime, *, deal_id: uuid.UUID | None = None) -> int:
    """The minute's pass (and the email hook's, for one deal): returns how many cards it settled. Nothing while the setting is off."""
    if not await enabled(session):
        return 0
    done = await apply(session, await find(session, now, deal_id=deal_id), now)
    await session.commit()
    return done


async def reopen(session: AsyncSession, card_type: str, card_id: uuid.UUID, now: datetime) -> bool:
    """Put one resolved card back (the reopen tool; a rep's own Reopen is drafts.reopen). The card waits again, its reminder comes back with a fresh clock, and
    ``resolved_at`` stays as the marker: only what happens after it can clear the card again. The caller commits."""
    row = await session.get(DealDraftRecord if card_type == "draft" else DealDocumentRecord, card_id)
    if row is None or row.status != RESOLVED:
        return False
    if card_type == "draft":
        row.status = "needs_pricing" if row.pricing_required and row.pricing_approved_at is None else "draft"
    else:
        row.status = DOC_READY
    row.resolved_reason, row.resolved_activity_id, row.updated_at = None, None, now
    reminder = await session.scalar(select(ReminderRecord).where(ReminderRecord.item_type == ITEM_DRAFT, ReminderRecord.item_id == str(row.id), ReminderRecord.resolved_reason == REASON).order_by(ReminderRecord.resolved_at.desc()).limit(1))
    still_open = await session.scalar(select(ReminderRecord.id).where(ReminderRecord.item_type == ITEM_DRAFT, ReminderRecord.item_id == str(row.id), ReminderRecord.resolved_at.is_(None)))
    if reminder is not None and still_open is None:
        reminder.resolved_at = reminder.resolved_by_activity_id = reminder.resolved_reason = None
        reminder.clock_from, reminder.steps_sent = now, []
    return True
