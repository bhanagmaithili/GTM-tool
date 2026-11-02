"""Who used AI, how much, and what it cost: the audit admins see in Settings → AI usage.

Amounts only: what people asked stays in their own conversations.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.assistant.models import MessageRecord, ThreadRecord
from gtm.modules.assistant.playbooks import BY_KEY
from gtm.modules.assistant.schemas import CallRow, CostLine, DayCost, HealthDay, HealthTool, PersonUsage, UsageReport, ZippyHealth
from gtm.modules.research.views import audit as research_audit
from gtm.platform.ai import AiCall
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

FAILED = ("error", "truncated", "stopped")  # a refusal is an answer

PROVIDERS = {"serper": "Serper", "tinyfish": "TinyFish", "crawl4ai": "Crawl4AI"}


def model_label(key: str) -> str:
    """ "claude-opus-4-6" → "Claude Opus 4.6"; a dated id ("claude-haiku-4-5-20251001") drops its date; research's paid web
    calls read as what they did ("treg:serper.web.search" → "Web search · Serper"). Others stay as they are."""
    if key.startswith("treg:"):
        provider, _, job = key.removeprefix("treg:").partition(".")
        return f"{'Web search' if 'search' in job else 'Page read'} · {PROVIDERS.get(provider, provider)}"
    match = re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?", key)
    if not match:
        return key
    family, major, minor = match.groups()
    return f"Claude {family.capitalize()} {major}" + (f".{minor}" if minor else "")


def _money(value: Decimal | float | None) -> float:
    return round(float(value or 0), 5)  # as stored: a Haiku call is a fraction of a cent


# Research and prep count toward the Zippy allowance but aren't Zippy conversations.
NAMED = {"zippy.research.account": "Account research", "zippy.prep.call": "Call prep", "zippy.prep.meeting": "Meeting prep", "meetings.attendance": "Who joined a meeting", "outreach.tone_read": "Tone read", "feedback_read": "Reading feedback"}


def feature_label(key: str) -> str:
    """ "zippy.meeting_prep" → "Zippy · Prep me (meeting)"; other features keep their key, made readable."""
    if key in NAMED:
        return NAMED[key]
    base, _, rest = key.partition(".")
    if base != "zippy":
        return key.replace("_", " ").replace(".", " · ").capitalize()
    if not rest:
        return "Zippy · questions"
    playbook = BY_KEY.get(rest)
    if playbook is None:
        return f"Zippy · {rest.replace('_', ' ')}"
    return f"Zippy · {playbook.label}" + (f" ({playbook.where})" if playbook.where != "home" else "")


async def health(session: AsyncSession, days: int = 7) -> ZippyHealth:
    """Failed turns per day for System health. Counts and tool names only: what people asked stays in their own conversations."""
    today = datetime.now(UTC).date()
    window = [today - timedelta(days=days - 1 - back) for back in range(days)]
    day = cast(func.timezone("UTC", MessageRecord.created_at), Date)
    rows = (await session.execute(
        select(day, MessageRecord.status, MessageRecord.display["failures"])
        .where(MessageRecord.role == "zippy", MessageRecord.created_at >= datetime.combine(window[0], time.min, tzinfo=UTC))
    )).all()  # fmt: skip
    answers: Counter[date] = Counter()
    failed: Counter[date] = Counter()
    tools: Counter[str] = Counter()
    for when, status, failures in rows:
        answers[when] += 1
        if failures or status in FAILED:
            failed[when] += 1
        tools.update(failure.get("tool", "unknown") for failure in failures or [])
    return ZippyHealth(days=[HealthDay(day=d, answers=answers[d], failed=failed[d]) for d in window], tools=[HealthTool(tool=tool, failures=n) for tool, n in tools.most_common()])


async def report(session: AsyncSession, days: int) -> UsageReport:
    since = datetime.now(UTC) - timedelta(days=days)
    in_window = AiCall.created_at >= since
    cost, calls = func.coalesce(func.sum(AiCall.cost_usd), 0), func.count(AiCall.id)
    people_rows = (
        await session.execute(
            # Tokens in counts the whole prompt, cached parts included: nearly all of a Zippy prompt is read from the cache.
            select(AiCall.user_id, UserRecord.name, UserRecord.role, calls,
                   func.coalesce(func.sum(AiCall.input_tokens + AiCall.cache_read_tokens + AiCall.cache_write_tokens), 0),
                   func.coalesce(func.sum(AiCall.output_tokens), 0), cost, func.max(AiCall.created_at))
            .outerjoin(UserRecord, UserRecord.id == AiCall.user_id).where(in_window)
            .group_by(AiCall.user_id, UserRecord.name, UserRecord.role).order_by(cost.desc())
        )
    ).all()  # fmt: skip
    answers = dict(
        (
            await session.execute(
                select(ThreadRecord.user_id, func.count(MessageRecord.id))
                .join(ThreadRecord, ThreadRecord.id == MessageRecord.thread_id)
                .where(MessageRecord.role == "zippy", MessageRecord.created_at >= since).group_by(ThreadRecord.user_id)
            )
        ).all()
    )  # fmt: skip
    by_person = [
        PersonUsage(user=PersonRef(id=user_id, name=name or "Former teammate"), role=role, answers=answers.get(user_id, 0), calls=n,
                    input_tokens=int(inp), output_tokens=int(out), cost_usd=_money(spent), last_used=last)
        for user_id, name, role, n, inp, out, spent, last in people_rows if user_id
    ]  # fmt: skip

    async def lines(column, label) -> list[CostLine]:
        rows = (await session.execute(select(column, calls, cost).where(in_window).group_by(column).order_by(cost.desc()))).all()
        return [CostLine(key=key or "other", label=label(key or "other"), calls=n, cost_usd=_money(spent)) for key, n, spent in rows]

    day = cast(func.timezone("UTC", AiCall.created_at), Date)
    by_day = [DayCost(day=d, calls=n, cost_usd=_money(spent))
              for d, n, spent in (await session.execute(select(day, calls, cost).where(in_window).group_by(day).order_by(day))).all()]  # fmt: skip
    recent_rows = (
        await session.execute(select(AiCall, UserRecord.name).outerjoin(UserRecord, UserRecord.id == AiCall.user_id)
                              .where(in_window).order_by(AiCall.created_at.desc()).limit(50))
    ).all()  # fmt: skip
    recent = [
        CallRow(at=c.created_at, user=PersonRef(id=c.user_id, name=name or "Former teammate") if c.user_id else None, feature=c.feature,
                model=c.model, input_tokens=c.input_tokens, output_tokens=c.output_tokens, cache_read_tokens=c.cache_read_tokens,
                cost_usd=_money(c.cost_usd), outcome=c.outcome)
        for c, name in recent_rows
    ]  # fmt: skip
    # The totals count every call, as the breakdowns do: those no one asked for directly (an account's research) cost too.
    total = sum((float(spent or 0) for *_, spent, _last in people_rows), 0.0)
    month = await session.scalar(select(cost).where(AiCall.created_at >= func.date_trunc("month", func.now())))
    return UsageReport(
        days=days, total_usd=round(total, 5), calls=sum(row[3] for row in people_rows), people=len(by_person), month_usd=_money(month),
        by_person=by_person, by_feature=await lines(AiCall.feature, feature_label), by_model=await lines(AiCall.model, model_label), by_day=by_day, recent=recent,
        runs=await research_audit(session, since),
    )  # fmt: skip
