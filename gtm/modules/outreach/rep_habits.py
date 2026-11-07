"""A rep's own habits, read from what they actually sent (F3-a): how long their messages usually are, how they greet and sign off, and when they send. No AI.

Each is a plain proposed rule the rep OKs on My writing style. Length, greeting and sign-off go to the agent once OK'd. The send days and times are for the rep to see
(and for suggesting times): they say nothing about how to write, so they are never sent to the agent. A habit needs a real number of messages behind it, never a handful.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import draft_check
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.rep_learning_types import Learned
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.outreach.vocabulary import WRITTEN_CHANNELS

LOOK_BACK_DAYS, MIN_SAMPLES, MIN_SHARE, MIN_SEND_SAMPLES = 90, 8, 0.7, 10
SEND_KEY = "send:"
LABELS = {"email": "emails", "linkedin_message": "LinkedIn messages", "linkedin_connect": "connection notes"}
_GREETING = re.compile(r"^(hi|hello|hey|dear|good morning|good afternoon)\b", re.I)
_SIGN_OFF = re.compile(r"^(best regards|kind regards|warm regards|best wishes|all the best|best|regards|warmly|thanks|thank you|cheers|sincerely|talk soon|speak soon)\b[ ,.!]*$", re.I)
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _share(counter: Counter, total: int) -> tuple[str, int] | None:
    if not counter:
        return None
    word, n = counter.most_common(1)[0]
    return (word, n) if total and n / total >= MIN_SHARE else None


def _clock(hour: int) -> str:
    return f"{hour % 12 or 12} {'am' if hour < 12 else 'pm'}"


def habits(sent: list[tuple[str, datetime, str]], zone: ZoneInfo) -> dict[str, list[Learned]]:
    """For one rep's sent messages as (kind, when it went as naive UTC, words): rules by message type, and send times under ``all``."""
    out: dict[str, list[Learned]] = {}
    by_kind: dict[str, list[str]] = {}
    for kind, _, body in sent:
        by_kind.setdefault(kind, []).append(body)
    for kind, bodies in by_kind.items():
        if len(bodies) < MIN_SAMPLES:
            continue
        found: list[Learned] = []
        usual = statistics.median(len(body.split()) for body in bodies)
        found.append(Learned(f"length:{kind}", f"Your {LABELS.get(kind, kind)} are usually about {5 * round(usual / 5) or 5} words.", len(bodies)))
        if kind != "linkedin_connect":
            greetings = Counter(m.group(1).lower() for body in bodies if (m := _GREETING.match(body.strip())))
            if (top := _share(greetings, len(bodies))) is not None:
                found.append(Learned("greeting", f"You usually open with \"{top[0].capitalize()} {{first name}},\".", top[1]))
        if kind == "email":
            closings = Counter(m.group(1).lower() for body in bodies for line in [[x.strip() for x in body.strip().split("\n") if x.strip()]] if len(line) >= 2 and (m := _SIGN_OFF.match(line[-2])))
            if (top := _share(closings, len(bodies))) is not None:
                found.append(Learned("signoff", f"You usually sign off with \"{top[0].capitalize()},\".", top[1]))
        out[kind] = found
    if len(sent) >= MIN_SEND_SAMPLES:
        local = [moment.replace(tzinfo=UTC).astimezone(zone) for _, moment, _ in sent]
        days = Counter(moment.weekday() for moment in local)
        usual_days = [day for day, n in sorted(days.items()) if n / len(local) >= 0.15][:4]
        band = max(range(0, 22), key=lambda start: sum(1 for moment in local if start <= moment.hour < start + 3))
        inside = sum(1 for moment in local if band <= moment.hour < band + 3)
        if usual_days and inside / len(local) >= 0.5:
            names = ", ".join(_DAYS[day] for day in usual_days)
            out["all"] = [Learned(f"{SEND_KEY}times", f"You usually send on {names}, mostly between {_clock(band)} and {_clock(band + 3)} ({zone.key}).", len(local))]
    return out


async def sent_by_rep(session: AsyncSession, now: datetime) -> dict:
    """Each rep's sent written messages from the last 90 days, from the drafts themselves."""
    rows = (await session.execute(
        select(EnrollmentRecord.sender_id, OutreachDraftRecord.channel, OutreachDraftRecord.sent_at, OutreachDraftRecord.body)
        .join(EnrollmentRecord, EnrollmentRecord.id == OutreachDraftRecord.enrollment_id)
        .where(OutreachDraftRecord.sent_at >= now - timedelta(days=LOOK_BACK_DAYS), OutreachDraftRecord.channel.in_(WRITTEN_CHANNELS), OutreachDraftRecord.body.is_not(None), EnrollmentRecord.sender_id.is_not(None))
    )).all()  # fmt: skip
    found: dict = {}
    for rep_id, channel, sent_at, body in rows:
        if (body or "").strip():
            found.setdefault(rep_id, []).append((draft_check.kind_of(channel), sent_at, body))
    return found
