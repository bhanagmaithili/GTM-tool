"""M4 (spec 31.6), the deciding half: from everything now on a contact, what happened, who's suppressed, who's in cool-down, and who a person should answer."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.meetings.work import is_customer_only
from gtm.modules.migration import journal
from gtm.modules.migration.models import MigrationBatchRecord
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.modules.sequences.rules import TOUCHES

COOL_DOWN = timedelta(days=30)
FOLLOW_UP_WITHIN = timedelta(days=90)
FOLLOW_UP_ACTION = "follow_up_personally"
OPTED_OUT, BOUNCED, NEGATIVE, POSITIVE, OUT_OF_OFFICE, NO_REPLY, NONE = "opted_out", "bounced", "replied_negative", "replied_positive", "out_of_office", "no_reply", "none"
_QUOTED = re.compile(r"(^|\n)\s*(>|on .{0,120} wrote:|from: |-{2,} ?original message|sent from my )", re.IGNORECASE)
_OOO = re.compile(r"\b(out of (the )?office|auto(matic)?[- ]?(reply|response)|on (annual |parental |maternity |paternity |sick )?leave|away from (the |my )?(office|desk)|limited access to (my )?e-?mail|on vacation|on holiday)\b", re.IGNORECASE)
_OPT_OUT = re.compile(r"\b(remove me|take me off|unsubscribe|stop e-?mailing|stop contacting|do not (contact|e-?mail)|don'?t (contact|e-?mail)|opt(ing)? out)\b", re.IGNORECASE)
_NEGATIVE = re.compile(r"\b(not interested|no interest|no thanks|no thank you|not a (good )?fit|not looking|no need|not relevant|please stop|wrong person|not the right person|we'?re all set|we are all set)\b", re.IGNORECASE)
_READ = text(
    """
    SELECT a.id, a.contact_id, a.type, a.medium, a.source, a.external_source, a.created_at, a.email_from, left(a.content, 1500) AS content,
           a.metadata->>'event' AS event, a.metadata->>'event_type' AS event_type, a.metadata->>'reply_class' AS reply_class, a.metadata->>'lead_email' AS lead_email
    FROM activities a WHERE a.contact_id IS NOT NULL AND a.type = ANY(:types)
    """
)
_CONTACTS = text(
    """
    SELECT c.id, c.first_name, c.last_name, c.email, c.do_not_contact, c.email_status, c.sequence_status, c.instantly_status, c.assigned_to_id, c.sdr_id, c.last_touched_at, c.touch_count, c.last_channel, c.history_outcome, c.cooldown_until, u.name AS owner_name
    FROM contacts c LEFT JOIN users u ON u.id = coalesce(c.sdr_id, c.assigned_to_id)
    """
)


def _latest_part(body: str | None) -> str:
    """What they wrote, without the quoted thread under it: our own emails quote an unsubscribe line."""
    plain = body or ""
    found = _QUOTED.search(plain)
    return plain[: found.start()] if found else plain


def classify_reply(body: str | None) -> str:
    """Out of office, opted out, negative, or positive. A reply it can't read counts as positive, because that means a person reads it and no campaign goes."""
    latest = _latest_part(body)
    if _OOO.search(latest):
        return OUT_OF_OFFICE
    if _OPT_OUT.search(latest):
        return OPTED_OUT
    return NEGATIVE if _NEGATIVE.search(latest) else POSITIVE


@dataclass
class Facts:
    touches: int = 0
    last_touch: datetime | None = None
    last_channel: str | None = None
    last_email: datetime | None = None
    last_reply: tuple[datetime, str, uuid.UUID] | None = None
    last_positive: tuple[datetime, uuid.UUID] | None = None
    opted_out: bool = False
    bounced: bool = False
    has_history_rows: bool = False
    rows: list[Any] = field(default_factory=list)


def _event_of(row: Any) -> str:
    event = (row.event or row.event_type or "").lower()
    for word, name in (("bounce", "bounced"), ("unsub", "unsubscribed"), ("repl", "replied"), ("open", "opened"), ("click", "opened"), ("sent", "sent"), ("interest", "interest")):
        if word in event:
            return name
    return ""


def _gather(rows: list[Any], addresses: dict[uuid.UUID, str]) -> dict[uuid.UUID, Facts]:
    facts: dict[uuid.UUID, Facts] = {}
    for row in rows:
        fact = facts.setdefault(row.contact_id, Facts())
        fact.rows.append(row)
        fact.has_history_rows = fact.has_history_rows or row.external_source == "instantly_history"
    for contact_id, fact in facts.items():
        address = addresses.get(contact_id, "")
        for row in fact.rows:
            event = _event_of(row)
            same_address = not row.lead_email or row.lead_email.lower() == address
            if event == "bounced":
                fact.bounced = fact.bounced or same_address
                continue
            if event == "unsubscribed":
                fact.opted_out = True
                continue
            if event in ("opened", "interest") and row.reply_class != POSITIVE:
                continue
            # What the old sync and webhook logged is replaced by the real emails once those are in, or everything would count twice.
            if fact.has_history_rows and row.source == "instantly" and row.external_source != "instantly_history":
                continue
            inbound = event == "replied" or (row.type == "email" and row.email_from and address and address in row.email_from.lower())
            if inbound or event == "interest":
                kind = row.reply_class or classify_reply(row.content)
                fact.opted_out = fact.opted_out or kind == OPTED_OUT
                if fact.last_reply is None or row.created_at > fact.last_reply[0]:
                    fact.last_reply = (row.created_at, kind, row.id)
                if kind == POSITIVE and (fact.last_positive is None or row.created_at > fact.last_positive[0]):
                    fact.last_positive = (row.created_at, row.id)
            if event == "interest":
                continue
            fact.touches += 1
            if fact.last_touch is None or row.created_at > fact.last_touch:
                fact.last_touch, fact.last_channel = row.created_at, row.medium or row.type
            if row.type == "email" and (fact.last_email is None or row.created_at > fact.last_email):
                fact.last_email = row.created_at
    return facts


def outcome_of(contact: Any, fact: Facts) -> str:
    if fact.opted_out or (contact.sequence_status or "").lower() == "unsubscribed":
        return OPTED_OUT
    if fact.bounced or (contact.sequence_status or "").lower() == "bounced" or contact.email_status == "bounced":
        return BOUNCED
    if fact.last_reply:
        return fact.last_reply[1]
    if (contact.sequence_status or "").lower() == "not_interested":
        return NEGATIVE
    if (contact.sequence_status or "").lower() in ("interested", "meeting_booked"):
        return POSITIVE
    return NO_REPLY if fact.touches else NONE


async def _follow_up_task(session: AsyncSession, batch: MigrationBatchRecord, contact: Any, activity_id: uuid.UUID, now: datetime) -> bool:
    key = f"migration:follow-up:{contact.id}"
    if await session.scalar(text("SELECT 1 FROM tasks WHERE system_key = :key LIMIT 1"), {"key": key}) or await is_customer_only(session, "contact", contact.id):
        return False
    name = " ".join(part for part in (contact.first_name, contact.last_name) if part) or contact.email or "this contact"
    owner = contact.sdr_id or contact.assigned_to_id
    await journal.insert_row(session, batch, "tasks", {
        "id": str(uuid.uuid4()), "entity_type": "contact", "entity_id": str(contact.id), "task_type": "system", "title": f"Follow up personally: {name}"[:500], "description": "They replied positively in the last 90 days, so they get no campaign.", "status": "open", "priority": "medium", "source": TASK_SOURCE,
        "recommended_action": FOLLOW_UP_ACTION, "action_payload": {"activity_id": str(activity_id), "contact_id": str(contact.id)}, "system_key": key, "due_at": now.isoformat(), "assigned_to_id": str(owner) if owner else None, "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }, now=now)  # fmt: skip
    return True


async def derive(session: AsyncSession, batch: MigrationBatchRecord, now: datetime) -> dict[str, Any]:
    """Sets each contact's derived fields, suppression and cool-down. Running it again only changes what's changed."""
    contacts = (await session.execute(_CONTACTS)).all()
    rows = (await session.execute(_READ, {"types": list(TOUCHES)})).all()
    facts = _gather(rows, {contact.id: (contact.email or "").strip().lower() for contact in contacts})
    tally = {"with_history": 0, "bounced": 0, "suppressed": 0, "cool_down": 0, "follow_up_tasks": 0}
    by_rep: dict[str, dict[str, int]] = {}
    for contact in contacts:
        fact = facts.get(contact.id, Facts())
        outcome = outcome_of(contact, fact)
        rep = by_rep.setdefault(contact.owner_name or "Unassigned", {"with_history": 0, "bounced": 0, "suppressed": 0, "cool_down": 0})
        changes: dict[str, Any] = {}
        if fact.touches != (contact.touch_count or 0):
            changes["touch_count"] = fact.touches
        if fact.last_touch and fact.last_touch != contact.last_touched_at:
            changes.update(last_touched_at=fact.last_touch.isoformat(), last_channel=fact.last_channel)
        if outcome != (contact.history_outcome or NONE) or contact.history_outcome is None:
            changes["history_outcome"] = outcome
        # Whatever else happened: someone can have opted out and bounced, and the address is still bad.
        if (outcome == BOUNCED or fact.bounced) and contact.email_status != "bounced" and contact.email:
            changes["email_status"] = "bounced"
        if outcome in (OPTED_OUT, NEGATIVE) and not contact.do_not_contact:
            changes.update(do_not_contact=True, do_not_contact_reason="Opted out in the campaign history" if outcome == OPTED_OUT else "Negative reply in the campaign history", do_not_contact_at=now.isoformat())
        until = (fact.last_email + COOL_DOWN).date() if fact.last_email and now - fact.last_email < COOL_DOWN else None
        if until and until != contact.cooldown_until:
            changes["cooldown_until"] = until.isoformat()
        if changes:
            changes.update(migration_batch_id=str(batch.id), updated_at=now.isoformat())
            await journal.update_row(session, batch, "contacts", {"id": str(contact.id)}, changes, now)
        suppressed = contact.do_not_contact or outcome in (OPTED_OUT, NEGATIVE)
        for name, applies in (("with_history", fact.touches > 0), ("bounced", outcome == BOUNCED), ("suppressed", suppressed), ("cool_down", bool(until or (contact.cooldown_until and contact.cooldown_until > now.date())))):
            if applies:
                tally[name] += 1
                rep[name] += 1
        if outcome == POSITIVE and not suppressed and fact.last_positive and now - fact.last_positive[0] < FOLLOW_UP_WITHIN and await _follow_up_task(session, batch, contact, fact.last_positive[1], now):
            tally["follow_up_tasks"] += 1
    return {**tally, "by_rep": [{"name": name, **numbers} for name, numbers in sorted(by_rep.items()) if any(numbers.values())]}
