"""Engagement in the API's words: the brief a board card shows, and the full picture a record page shows."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.engagement import settings as engagement_settings
from gtm.modules.engagement import store
from gtm.modules.engagement.rules import Event
from gtm.modules.engagement.schemas import (
    EngagementBrief, EngagementChannel, EngagementDetail, EngagementMeeting, EngagementPerson, EngagementThresholds, EngagementTouch,
    EngagementWeek,
)  # fmt: skip
from gtm.modules.engagement.summary import QUARTER, Summary, Thresholds, summarize
from gtm.platform.identity import UserRecord

LABELS = {
    "email_sent": "Email sent", "reply": "Email from them", "call": "Call", "conversation": "Conversation",
    "meeting": "Meeting held", "no_show": "Missed meeting", "linkedin": "LinkedIn", "whatsapp": "WhatsApp",
    "calendar": "Calendar: meeting set or accepted",
}  # fmt: skip
RECENT = 12
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("title", String))


class Names:
    """Who was on each touch: our teammates by user, their people by prospect."""

    def __init__(self, users: dict[uuid.UUID, str], people: dict[uuid.UUID, tuple[str, str | None]]):
        self.users, self.people = users, people

    def of(self, event: Event) -> str | None:
        if event.side == "rep":
            return self.users.get(event.rep_id) if event.rep_id else None
        named = [self.people[person][0] for person in event.persons if person in self.people]
        if len(named) > 2:
            return f"{named[0]} and {len(named) - 1} others"
        return " and ".join(named) or None


async def names(session: AsyncSession, events: list[Event]) -> Names:
    user_ids = {e.rep_id for e in events if e.rep_id}
    contact_ids = {person for e in events for person in e.persons}
    users = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(user_ids)))).all()) if user_ids else {}
    people: dict[uuid.UUID, tuple[str, str | None]] = {}
    if contact_ids:
        for row in (await session.execute(select(_contacts).where(_contacts.c.id.in_(contact_ids)))).all():
            people[row.id] = (" ".join(part for part in (row.first_name, row.last_name) if part) or "Unnamed prospect", row.title)
    return Names({k: v or "Former teammate" for k, v in users.items()}, people)


def touch(event: Event, found: store.Found, who: Names) -> EngagementTouch:
    said = found.said.get(event.activity_id or event.meeting_id) if (event.activity_id or event.meeting_id) else None
    return EngagementTouch(at=event.at, side=event.side, channel=event.channel, kind=event.kind, label=LABELS.get(event.kind, event.kind),
                           detail=said or None, who=who.of(event))  # fmt: skip


def brief(summary: Summary, found: store.Found, who: Names) -> EngagementBrief:
    upcoming = summary.next_meeting
    return EngagementBrief(
        state=summary.state, label=summary.label, reason=summary.reason,
        last_rep=touch(summary.last_rep, found, who) if summary.last_rep else None,
        last_client=touch(summary.last_client, found, who) if summary.last_client else None,
        since_reply=summary.since_reply,
        last_touch_at=max((e.at for e in (summary.last_rep, summary.last_client) if e), default=None),
        next_meeting=EngagementMeeting(id=upcoming.id, title=upcoming.title, at=upcoming.at) if upcoming else None,
    )  # fmt: skip


async def board(session: AsyncSession, deal_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, tuple[Summary, EngagementBrief]]:
    """Every listed deal's summary (filters read it) and brief (the card shows it)."""
    if not deal_ids:
        return {}
    thresholds = await engagement_settings.thresholds(session)
    found = await store.deals(session, deal_ids, now)
    summaries = {deal_id: summarize(f.events, now=now, thresholds=thresholds, upcoming=f.upcoming) for deal_id, f in found.items()}
    who = await names(session, [e for s in summaries.values() for e in (s.last_rep, s.last_client) if e])
    return {deal_id: (summaries[deal_id], brief(summaries[deal_id], found[deal_id], who)) for deal_id in deal_ids}


@dataclass
class Tally:
    """One of their people: our touches, their responses, and when each side last moved."""

    rep: int = 0
    client: int = 0
    last_at: datetime | None = None
    last_response_at: datetime | None = None


def tally(events: list[Event], now: datetime, since: datetime | None = None) -> dict[uuid.UUID, Tally]:
    people: dict[uuid.UUID, Tally] = {}
    for event in events:
        if not event.counts or event.at > now or (since and event.at < since):
            continue
        for person in event.persons:
            entry = people.setdefault(person, Tally())
            entry.last_at = max(entry.last_at or event.at, event.at)
            if event.side == "rep":
                entry.rep += 1
            else:
                entry.client += 1
                entry.last_response_at = max(entry.last_response_at or event.at, event.at)
    return people


def _stamp(at: datetime | None) -> float:
    return at.timestamp() if at else 0.0


def _people(found: store.Found, now: datetime, who: Names) -> list[EngagementPerson]:
    """Their people with a touch in the last 90 days: who answers most, then most recently, first."""
    found_people = tally(found.events, now, since=now - QUARTER)
    ranked = sorted(found_people.items(), key=lambda item: (-item[1].client, -_stamp(item[1].last_response_at), -item[1].rep))
    return [
        EngagementPerson(id=person, name=who.people.get(person, ("Unnamed prospect", None))[0], title=who.people.get(person, ("", None))[1],
                         rep_touches=t.rep, responses=t.client, last_response_at=t.last_response_at)  # fmt: skip
        for person, t in ranked
    ]


async def detail(session: AsyncSession, found: store.Found, now: datetime, thresholds: Thresholds | None = None) -> EngagementDetail:
    """The full picture for one deal, account or prospect."""
    thresholds = thresholds or await engagement_settings.thresholds(session)
    summary = summarize(found.events, now=now, thresholds=thresholds, upcoming=found.upcoming)
    recent = [event for event in found.events if event.at <= now][:RECENT]
    who = await names(session, [*recent, *(e for e in (summary.last_rep, summary.last_client) if e),
                                *(e for e in found.events if e.persons and e.at >= now - QUARTER)])  # fmt: skip
    return EngagementDetail(
        **brief(summary, found, who).model_dump(),
        rep_30d=summary.rep_30d, client_30d=summary.client_30d, rep_90d=summary.rep_90d, client_90d=summary.client_90d,
        meetings_90d=summary.meetings_90d, response_rate_90d=summary.response_rate_90d, people_engaged_90d=summary.people_engaged_90d,
        momentum=summary.momentum, topic=found.topic,
        weeks=[EngagementWeek(start=w.start, rep=w.rep, client=w.client, meetings=w.meetings) for w in summary.weeks],
        channels=[EngagementChannel(channel=c, rep=r, client=t) for c, (r, t) in sorted(summary.channels.items(), key=lambda item: -sum(item[1]))],
        recent=[touch(event, found, who) for event in recent],
        people=_people(found, now, who),
        thresholds=EngagementThresholds(**asdict(thresholds)),
    )  # fmt: skip
