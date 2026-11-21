"""Who answered a campaign's people in a period, by any channel, and with what tone (S-1.3, S-1.6): the same answers as the Responded card.

An answer is an email back (mail the rep's inbox stored from the person, or a reply row), a LinkedIn reply, or a CONNECTED call. A connection request that was only accepted is not an answer.
The tone is the answer's own: a reply's stored read (``reply_tone.outcome_of``), a call's disposition flags (``reach_model.call_tone``); one nobody has read is "other".
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import lifecycle, touch_owners
from gtm.modules.analytics.journey_tables import touches
from gtm.modules.analytics.reach_model import call_tone
from gtm.modules.analytics.window import Window
from gtm.modules.outreach import reply_tone
from gtm.modules.reports import calls as call_rules
from gtm.modules.reports import mail

CALL_MATCH = dt.timedelta(days=1)  # a connected call belongs to a campaign's call step made within a day of it


@dataclass
class Answer:
    at: dt.datetime
    channel: str  # "email", "linkedin" or "call"
    tone: str  # "positive", "negative" or "other"


@dataclass
class Answers:
    by_contact: dict[uuid.UUID, list[Answer]] = field(default_factory=dict)
    connected_calls: dict[uuid.UUID, list[dt.datetime]] = field(default_factory=dict)

    def latest(self, contact: uuid.UUID) -> Answer | None:
        found = self.by_contact.get(contact)
        return max(found, key=lambda answer: answer.at) if found else None

    def call_connected_near(self, contact: uuid.UUID | None, at: dt.datetime | None) -> bool:
        return bool(contact and at and any(abs(when - at) <= CALL_MATCH for when in self.connected_calls.get(contact, ())))


async def load(session: AsyncSession, window: Window, contacts: set[uuid.UUID]) -> Answers:
    found = Answers()
    if not contacts:
        return found

    def add(contact: uuid.UUID | None, at: dt.datetime, channel: str, tone: str) -> None:
        if contact in contacts:
            found.by_contact.setdefault(contact, []).append(Answer(at, channel, tone))

    index = await mail.index_of(session)
    for row in await mail.load_rows(session, window.start, window.end):
        if row.contact_id in contacts and (mail.kind(row) == "reply" or mail.received(row)) and not (mail.kind(row) == "send" and mail.is_send(row, index)):
            add(row.contact_id, row.created_at, "email", reply_tone.outcome_of(mail.meta_of(row)))
    channel = func.coalesce(func.nullif(func.lower(touches.c.medium), ""), func.lower(touches.c.type))
    for row in (await session.execute(
        select(touches.c.contact_id, touches.c.created_at, touches.c.metadata["reply_tone"].astext.label("tone"), touches.c.metadata["reply_tone_confidence"].astext.label("confidence"))
        .where(channel == "linkedin", touches.c.metadata["event"].astext == "reply_received", touches.c.created_at >= window.start, touches.c.created_at < window.end, touches.c.contact_id.in_(contacts),
               lifecycle.not_outreach_off(touches.c.contact_id, touches.c.deal_id, touches.c.created_at))
    )).all():  # fmt: skip
        add(row.contact_id, row.created_at, "linkedin", reply_tone.outcome_of({"reply_tone": row.tone, "reply_tone_confidence": row.confidence}))
    kinds = await call_rules.dispositions(session)
    for call in await call_rules.load(session, window.start, window.end, await touch_owners.touch_owners(session)):
        if call.connected and call.contact_id in contacts:
            found.connected_calls.setdefault(call.contact_id, []).append(call.at)
            add(call.contact_id, call.at, "call", call_tone(kinds.flags.get(call.disposition or "")))
    return found
