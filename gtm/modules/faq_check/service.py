"""The daily FAQ check (Rakesh, 25 Nov 2026): each rep is asked two approved FAQs a day, in a round robin, in a popup they answer before they go on.

Who: AEs and SDRs. Which FAQs: the approved ones of the workspace they are in (their own side, and the ones marked both). Round robin: every rep goes through the approved FAQs in the
order they were added, two at a time, and starts again after the last; the place is the last FAQ of their latest check, so a new FAQ is picked up when its turn comes.
Once a day: not again until 24 hours after they last answered. Never trusted: a check that was started and not answered is the same two questions next time, and the percentage is only for them to see.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Any

import anthropic
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq.models import FaqRecord
from gtm.modules.faq_check import grading
from gtm.modules.faq_check.models import FaqCheckRecord
from gtm.modules.faq_check.schemas import CheckedAnswer, CheckQuestion, FaqCheckAnswers, FaqCheckResult, FaqCheckToday
from gtm.platform import ai, workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

ROLES = frozenset({"ae", "sdr"})
PER_CHECK = 2
COOLDOWN = timedelta(hours=24)
# The FAQs a rep is asked, by the workspace they are working in; Marketing has none.
POOLS = {workspace.SALES: ("sales", "both"), workspace.PARTNER: ("partner", "both")}


async def _pool(session: AsyncSession) -> list[FaqRecord]:
    sides = POOLS.get(workspace.current(session))
    if not sides:
        return []
    rows = (await session.scalars(select(FaqRecord).where(FaqRecord.status == "approved", FaqRecord.workspace.in_(sides)))).all()
    return sorted(rows, key=lambda row: (row.created_at, str(row.id)))


def _place(check: FaqCheckRecord | None) -> tuple[datetime, str] | None:
    """Where the round robin carries on from: the last FAQ of the latest check."""
    last = check.items[-1] if check and check.items else None
    return (datetime.fromisoformat(last["faq_created_at"]), last["faq_id"]) if last else None


def pick(pool: list[FaqRecord], place: tuple[datetime, str] | None, count: int = PER_CHECK) -> list[FaqRecord]:
    """The next ``count`` FAQs after ``place``, starting again from the first once the last has been asked."""
    after = [faq for faq in pool if place is None or (faq.created_at, str(faq.id)) > place]
    return (after + [faq for faq in pool if faq not in after])[:count]


def _view(check: FaqCheckRecord) -> FaqCheckToday:
    return FaqCheckToday(due=True, check_id=check.id, questions=[CheckQuestion(faq_id=uuid.UUID(item["faq_id"]), question=item["question"]) for item in check.items])


async def today(session: AsyncSession, actor: Actor, now: datetime | None = None) -> FaqCheckToday:
    """The two questions this rep is asked now, or not due: not a rep, answered within 24 hours, or nothing approved to ask."""
    now = now or utc_now_naive()
    # An admin looking at the CRM as a rep (view as) is read-only and must not start, answer or use up that rep's check.
    if actor.role not in ROLES or actor.impersonated_by:
        return FaqCheckToday(due=False)
    latest = await session.scalar(select(FaqCheckRecord).where(FaqCheckRecord.user_id == actor.user_id).order_by(FaqCheckRecord.created_at.desc()).limit(1))
    if latest is not None and latest.completed_at is None:
        return _view(latest)  # asked and not answered: the same two
    if latest is not None and latest.completed_at is not None and now - latest.completed_at < COOLDOWN:
        return FaqCheckToday(due=False)
    chosen = pick(await _pool(session), _place(latest))
    if not chosen:
        return FaqCheckToday(due=False)
    check = FaqCheckRecord(
        id=uuid.uuid4(), user_id=actor.user_id, created_at=now,
        items=[{"faq_id": str(faq.id), "faq_created_at": faq.created_at.isoformat(), "question": faq.question, "correct_answer": faq.answer} for faq in chosen],
    )  # fmt: skip
    session.add(check)
    await session.commit()
    return _view(check)


async def answer(session: AsyncSession, client: anthropic.AsyncAnthropic | None, actor: Actor, check_id: uuid.UUID, body: FaqCheckAnswers, now: datetime | None = None) -> FaqCheckResult:
    """Marks the answers by meaning and keeps them. A check answered already is shown again, not marked twice."""
    now = now or utc_now_naive()
    if actor.impersonated_by:
        raise Forbidden("Viewing as someone is read-only, so their FAQ check can't be answered.")
    check = await session.get(FaqCheckRecord, check_id, with_for_update=True)
    if check is None or check.user_id != actor.user_id:
        raise NotFound("That check isn't yours.")
    if check.completed_at is not None:
        return _result(check)
    given = {entry.faq_id: entry.answer.strip() for entry in body.answers}
    if any(not given.get(uuid.UUID(item["faq_id"])) for item in check.items):
        raise Unprocessable("Answer every question before you check.")
    over_budget = await ai.workspace_blocked(session)  # asked once here: marking itself leaves the session alone, so both answers are marked at the same time
    grades = await asyncio.gather(*[grading.grade(session, None if over_budget else client, actor.user_id, item["question"], item["correct_answer"], given[uuid.UUID(item["faq_id"])]) for item in check.items])
    items: list[dict[str, Any]] = []
    for item, found in zip(check.items, grades, strict=True):
        items.append({**item, "answer": given[uuid.UUID(item["faq_id"])], "match_percent": found.match_percent if found else None, "mistakes": found.mistakes if found else [], "missing": found.missing if found else []})
    marked = [item["match_percent"] for item in items if item["match_percent"] is not None]
    check.items, check.percent, check.completed_at = items, round(sum(marked) / len(marked)) if marked else None, now
    await session.commit()
    return _result(check)


def _result(check: FaqCheckRecord) -> FaqCheckResult:
    return FaqCheckResult(
        percent=check.percent,
        items=[CheckedAnswer(question=i["question"], your_answer=i.get("answer", ""), correct_answer=i["correct_answer"], match_percent=i.get("match_percent"), mistakes=i.get("mistakes", []), missing=i.get("missing", [])) for i in check.items],
    )  # fmt: skip
