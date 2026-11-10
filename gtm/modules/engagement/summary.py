"""How engagement is going, from the events: one state with its reason, the counts behind it, and the trend.

States, first match wins (the day thresholds are the workspace's, Settings → Pipeline):
- Not started: no touches on either side (Engaged if a meeting is booked).
- Waiting on us: they reached out and nobody on our side has since, for ``reply_hours`` or more; a booked meeting
  doesn't answer their email.
- Engaged: a meeting is booked, or they engaged within ``engaged_days``.
- Cooling: they last engaged within ``cooling_days``.
- Chasing: they've been quiet longer, or never engaged, but we touched them within ``rep_days``.
- Gone quiet: neither side in that time.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from gtm.modules.engagement.rules import Event, Upcoming

STATES = {
    "engaged": "Engaged", "waiting_on_us": "Waiting on us", "cooling": "Cooling", "chasing": "Chasing",
    "gone_quiet": "Gone quiet", "not_started": "Not started",
}  # fmt: skip
WEEKS = 12
MONTH, QUARTER, MOMENTUM = timedelta(days=30), timedelta(days=90), timedelta(days=28)


@dataclass(frozen=True)
class Thresholds:
    engaged_days: int = 14
    cooling_days: int = 45
    rep_days: int = 14
    reply_hours: int = 24

    @classmethod
    def from_settings(cls, raw: object) -> Thresholds:
        data = raw if isinstance(raw, dict) else {}
        base = cls()

        def pick(name: str, low: int, high: int) -> int:
            value = data.get(name)
            return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else getattr(base, name)

        engaged = pick("engaged_days", 1, 90)
        return cls(engaged_days=engaged, cooling_days=max(pick("cooling_days", 2, 365), engaged + 1), rep_days=pick("rep_days", 1, 90),
                   reply_hours=pick("reply_hours", 1, 240))  # fmt: skip


@dataclass(frozen=True)
class Week:
    start: date
    rep: int
    client: int
    meetings: int


@dataclass
class Summary:
    state: str
    reason: str
    last_rep: Event | None
    last_client: Event | None
    since_reply: int
    next_meeting: Upcoming | None
    rep_30d: int = 0
    client_30d: int = 0
    meetings_90d: int = 0
    rep_90d: int = 0
    client_90d: int = 0
    people_engaged_90d: int = 0
    momentum: str | None = None
    weeks: list[Week] = field(default_factory=list)
    channels: dict[str, tuple[int, int]] = field(default_factory=dict)
    engaged_people: set[uuid.UUID] = field(default_factory=set)
    last_asking: Event | None = None  # the client's newest message that waits on an answer (what "waiting on us" is judged by)

    @property
    def label(self) -> str:
        return STATES[self.state]

    @property
    def response_rate_90d(self) -> float | None:
        return round(min(1.0, self.client_90d / self.rep_90d), 2) if self.rep_90d else None


def ago(then: datetime, now: datetime) -> str:
    days = (now - then).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def _span(then: datetime, now: datetime) -> str:
    """'in 3 weeks', for "no reply in …"."""
    return ago(then, now).removesuffix(" ago").replace("today", "a day").replace("yesterday", "a day")


def _touches(count: int) -> str:
    return f"{count} touch{'es' if count != 1 else ''}"


def _week(day: datetime) -> date:
    return (day - timedelta(days=day.weekday())).date()


def summarize(events: list[Event], *, now: datetime, thresholds: Thresholds, upcoming: list[Upcoming] | None = None) -> Summary:
    """Events are naive UTC; the state is as of ``now``."""
    counted = sorted((e for e in events if e.counts and e.at <= now), key=lambda e: e.at, reverse=True)
    rep = [e for e in counted if e.side == "rep"]
    client = [e for e in counted if e.side == "client"]
    last_rep, last_client = (rep[0] if rep else None), (client[0] if client else None)
    since_reply = sum(1 for e in rep if last_client is None or e.at > last_client.at)
    nxt = next((m for m in sorted(upcoming or [], key=lambda m: m.at) if m.at >= now), None)
    last_asking = next((e for e in client if not e.ack), None)
    state, reason = _state(last_rep, last_client, since_reply, nxt, now, thresholds, last_asking)

    summary = Summary(state, reason, last_rep, last_client, since_reply, nxt)
    summary.last_asking = last_asking
    month, quarter = now - MONTH, now - QUARTER
    summary.rep_30d = sum(1 for e in rep if e.at >= month)
    summary.client_30d = sum(1 for e in client if e.at >= month)
    summary.rep_90d = sum(1 for e in rep if e.at >= quarter)
    summary.client_90d = sum(1 for e in client if e.at >= quarter)
    summary.meetings_90d = sum(1 for e in client if e.kind == "meeting" and e.at >= quarter)
    summary.engaged_people = {person for e in client if e.at >= quarter for person in e.persons}
    summary.people_engaged_90d = len(summary.engaged_people)
    recent = sum(1 for e in client if e.at >= now - MOMENTUM)
    before = sum(1 for e in client if now - 2 * MOMENTUM <= e.at < now - MOMENTUM)
    if recent or before:
        summary.momentum = "up" if recent > before * 1.25 and recent - before >= 1 else "down" if recent < before * 0.75 else "steady"
    this_week = _week(now)
    weeks = {this_week - timedelta(weeks=offset): [0, 0, 0] for offset in range(WEEKS)}
    for e in counted:
        bucket = weeks.get(_week(e.at))
        if bucket is not None:
            bucket[0 if e.side == "rep" else 1] += 1
            bucket[2] += e.kind == "meeting" and e.side == "client"
    summary.weeks = [Week(start, *weeks[start]) for start in sorted(weeks)]
    for e in counted:
        if e.at >= quarter:
            ours, theirs = summary.channels.get(e.channel, (0, 0))
            summary.channels[e.channel] = (ours + (e.side == "rep"), theirs + (e.side == "client"))
    return summary


def _state(last_rep: Event | None, last_client: Event | None, since_reply: int, nxt: Upcoming | None, now: datetime,
           t: Thresholds, last_asking: Event | None = None) -> tuple[str, str]:  # fmt: skip
    if last_rep is None and last_client is None:
        return ("engaged", "A meeting is booked") if nxt else ("not_started", "No touches yet on either side")
    client_days = (now - last_client.at).total_seconds() / 86_400 if last_client else None
    rep_days = (now - last_rep.at).total_seconds() / 86_400 if last_rep else None
    # Only a message that waits on an answer can leave them waiting on us: not their thank-you or a calendar notice.
    unanswered = last_asking is not None and (last_rep is None or last_asking.at > last_rep.at)
    asking_days = (now - last_asking.at).total_seconds() / 86_400 if last_asking else None
    if unanswered and asking_days * 24 >= t.reply_hours and asking_days <= t.cooling_days:
        return "waiting_on_us", f"They reached out {ago(last_asking.at, now)}; nobody on our side has since"
    if nxt:
        return "engaged", "A meeting is booked"
    if client_days is not None and client_days <= t.engaged_days:
        return "engaged", f"Last heard from them {ago(last_client.at, now)}"
    if client_days is not None and client_days <= t.cooling_days:
        tail = f" · {_touches(since_reply)} from us since" if since_reply else ""
        return "cooling", f"Last heard from them {ago(last_client.at, now)}{tail}"
    if rep_days is not None and rep_days <= t.rep_days:
        if last_client is None:
            return "chasing", f"No response yet · {_touches(since_reply)} from us"
        return "chasing", f"No response in {_span(last_client.at, now)} · {_touches(since_reply)} from us since"
    latest = max(e.at for e in (last_rep, last_client) if e)
    return "gone_quiet", f"Nothing from either side in {_span(latest, now)}"
