"""'Mark answered' and the check that the answer is really live (slot marketing.answer_check, a Studio check seeded OFF).

Marking a card answered records the answer link and asks for a check. The check is an ordinary audit slot run (the same machinery as every audit: the audit switch and the slot's own switch, both OFF
until Rakesh turns them on). Its result callback marks each card Verified (the link was found live and is the answer to that thread) or Not verified. Until the result is back the card says
"Waiting for check". When the check is off, or could not run, the card says "Not checked (check is off)" (or why): the CRM never shows an answer as verified without a result saying so, and a missing
result is "not checked", not "verified". Cards still waiting or not checked are picked up by the next check run, so switching the check on later catches up. Nothing is sent or posted.
"""
from __future__ import annotations

import logging
import uuid
from urllib.parse import urlsplit
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.community_watch import cards as card_creator
from gtm.modules.community_watch.schemas import AnswerCounts, AnswerWeek
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
KEY = "answer_check"
SLOT = "marketing.answer_check"
VERIFIED, UNVERIFIED, WAITING, NOT_CHECKED = "verified", "unverified", "waiting", "not_checked"


def is_reddit(url: str | None) -> bool:
    host = (urlsplit((url or "").strip()).hostname or "").lower()
    return host == "reddit.com" or host.endswith(".reddit.com")


def reddit_ids(url: str | None) -> tuple[str | None, str | None]:
    """(post id, comment id) of a Reddit link /r/<sub>/comments/<post>/<slug>/<comment>; the comment id is None for a link to the thread itself."""
    parts = [p for p in urlsplit((url or "").strip()).path.split("/") if p]
    if "comments" not in parts:
        return None, None
    rest = parts[parts.index("comments") + 1 :]
    return (rest[0] if rest else None), (rest[2] if len(rest) > 2 else None)


async def verify_reddit(card: Card, client: Any) -> tuple[str, str | None]:
    """The CRM's own check of a Reddit answer through Reddit's API (no Studio agent, no paid call): (status, plain reason). Verified only when the comment exists, is not removed or deleted and sits on the card's thread."""
    from gtm.integrations.brevo import ToolError

    post, comment = reddit_ids(card.answer_url)
    thread, _ = reddit_ids(card.thread_url)
    if not post:
        return NOT_CHECKED, "the answer link is not a Reddit comment link"
    if not comment:
        return UNVERIFIED, "the answer link goes to the thread, not to a comment of ours"
    if not thread:
        return NOT_CHECKED, "the thread link is not a Reddit thread link, so the answer cannot be matched to it"
    try:
        found = await client.comment(comment)
    except ToolError as why:
        return NOT_CHECKED, str(why)[:300]
    if found is None:
        return UNVERIFIED, "Reddit has no comment at that link"
    if found["removed"]:
        return UNVERIFIED, "the comment was removed or deleted"
    if found["post_id"] and found["post_id"] != thread:
        return UNVERIFIED, "the comment is on a different thread than this card's"
    return VERIFIED, None


async def check_reddit_cards(session: AsyncSession, only: list[Card] | None = None) -> tuple[int, int, int]:
    """Check answered Reddit cards that are Waiting or Not checked, through the Reddit connection. Returns (verified, not verified, not checked). Without the connection the cards say so and stay Not checked."""
    from gtm.modules.tool_sync import reddit_api_spec

    cards = only if only is not None else [c for c in await session.scalars(select(Card).where(Card.status == "answered", Card.answer_url.is_not(None), Card.verify_status.in_((WAITING, NOT_CHECKED))).order_by(Card.answered_at).limit(200)) if is_reddit(c.answer_url)]
    client = await reddit_api_spec.client_for(session) if cards else None
    ok = bad = other = 0
    now = utc_now_naive()
    for card in cards:
        if client is None:
            status, note = NOT_CHECKED, "Reddit is not connected (Settings > Integrations > Reddit (community reading))"
        else:
            status, note = await verify_reddit(card, client)
        card.verify_status, card.verify_run_id, card.verify_note = status, None, note
        card.verify_checked_at = now if status in (VERIFIED, UNVERIFIED) else None
        ok, bad, other = ok + (status == VERIFIED), bad + (status == UNVERIFIED), other + (status == NOT_CHECKED)
    await session.commit()
    return ok, bad, other


async def audit_row(session: AsyncSession):
    from gtm.modules.marketing_plan.audit_models import AuditRecord

    return await session.scalar(select(AuditRecord).where(AuditRecord.key == KEY))


async def is_off(session: AsyncSession) -> bool:
    """True when the check will not run: the audit switch is off, or this slot is off or not set up."""
    from gtm.modules.marketing_plan import audits_run

    audit = await audit_row(session)
    return audit is None or not audit.enabled or not await audits_run.enabled(session)


def label(card: Card, off: bool) -> str | None:
    """What the card says about its answer link. None for a card with no answer."""
    if card.status != "answered":
        return None
    status = card.verify_status or NOT_CHECKED
    if status == VERIFIED:
        return "Verified live"
    if status == UNVERIFIED:
        return f"Not verified: {card.verify_note}" if card.verify_note else "Not verified"
    if status == WAITING:
        return "Waiting for check"
    if is_reddit(card.answer_url) and card.verify_note:  # a Reddit answer is checked by the CRM itself, whatever the Studio audit switch says
        return f"Not checked ({card.verify_note})"
    if off:
        return "Not checked (check is off)"
    return f"Not checked ({card.verify_note})" if card.verify_note else "Not checked"


async def _mark_not_checked(session: AsyncSession, card_ids: list[uuid.UUID], reason: str | None) -> None:
    for card in await session.scalars(select(Card).where(Card.id.in_(card_ids), Card.verify_status == WAITING)):
        card.verify_status, card.verify_run_id, card.verify_note, card.verify_checked_at = NOT_CHECKED, None, (reason or "")[:300] or None, None
    await session.commit()


async def request(session: AsyncSession, card: Card, by: uuid.UUID | None) -> None:
    """After 'Mark answered': ask for the check. Whatever happens, the card ends up Waiting or Not checked, never Verified."""
    from gtm.modules.marketing_plan import audits_run

    card.verify_status, card.verify_run_id, card.verify_note, card.verify_checked_at = WAITING, None, None, None
    await session.commit()
    if is_reddit(card.answer_url):  # checked here through Reddit's API: needs the Reddit connection, not the Studio audit
        await check_reddit_cards(session, [card])
        return
    card_id = card.id
    audit = await audit_row(session)
    if audit is None:
        await _mark_not_checked(session, [card_id], "the answer check is not set up")
        return
    try:
        run = await audits_run.start(session, audit, by)
    except Unprocessable as why:
        await session.rollback()
        reason = why.detail or "it could not start"
        if "already running" in reason:
            return  # stays Waiting: the run in flight ends, then follow_up starts the next one with this card in it
        await _mark_not_checked(session, [card_id], reason)
        return
    if run.status == "failed":
        await release(session, run.id, run.error)
        await session.commit()


async def attach(session: AsyncSession, run: Any) -> list[dict[str, str]]:
    """Called by the run start: every answered card still waiting or not checked goes into this run. What Studio is asked to look at."""
    rows = await session.scalars(select(Card).where(Card.status == "answered", Card.answer_url.is_not(None), Card.verify_status.in_((WAITING, NOT_CHECKED)),
                                                    (Card.verify_run_id.is_(None)) | (Card.verify_status == NOT_CHECKED)).order_by(Card.answered_at).limit(200))  # fmt: skip
    out = []
    for card in rows:
        if is_reddit(card.answer_url):
            continue  # Reddit answers are checked by the CRM itself
        card.verify_status, card.verify_run_id, card.verify_note = WAITING, run.id, None
        out.append({"card_id": str(card.id), "answer_url": card.answer_url or "", "thread_url": card.thread_url})
    return out


async def release(session: AsyncSession, run_id: uuid.UUID, reason: str | None) -> None:
    """A check run that failed or timed out: its cards go back to Not checked, to be tried again by the next run."""
    for card in await session.scalars(select(Card).where(Card.verify_run_id == run_id, Card.verify_status == WAITING)):
        card.verify_status, card.verify_run_id, card.verify_note = NOT_CHECKED, None, (reason or "the check did not finish")[:300]


def _rows(raw: Any) -> list[dict[str, Any]]:
    rows = raw.get("findings") if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    return [r for r in rows or [] if isinstance(r, dict)]


def _yes(value: Any) -> bool:
    return value is True or (isinstance(value, str) and value.strip().lower() in ("true", "yes", "verified", "live"))


async def take_in(session: AsyncSession, run: Any, raw: Any) -> None:
    """The check's result: each card it was asked about is Verified only when the result says that card's answer is live. A card the result does not mention is Not checked (tried again later)."""
    waiting = list(await session.scalars(select(Card).where(Card.verify_run_id == run.id, Card.verify_status == WAITING)))
    by_id: dict[str, dict[str, Any]] = {}
    by_url: dict[str, dict[str, Any]] = {}
    for row in _rows(raw):
        if row.get("card_id"):
            by_id[str(row["card_id"])] = row
        if row.get("answer_url"):
            by_url[card_creator.same_thread(str(row["answer_url"]))] = row
    now = utc_now_naive()
    ok = bad = 0
    for card in waiting:
        row = by_id.get(str(card.id)) or by_url.get(card_creator.same_thread(card.answer_url or ""))
        said_url = str(row.get("answer_url") or "") if row else ""
        if row is None or (said_url and card_creator.same_thread(said_url) != card_creator.same_thread(card.answer_url or "")):
            card.verify_status, card.verify_run_id, card.verify_note, card.verify_checked_at = NOT_CHECKED, None, "the check gave no result for this answer", None
            continue
        reason = (str(row.get("reason") or row.get("detail") or "").strip() or None)
        card.verify_run_id, card.verify_checked_at = None, now
        if _yes(row.get("verified")):
            card.verify_status, card.verify_note = VERIFIED, None
            ok += 1
        else:
            card.verify_status, card.verify_note = UNVERIFIED, (reason or "the answer was not found live at that link")[:300]
            bad += 1
    run.found, run.new_found, run.fixed = len(waiting), ok, bad
    run.summary = str(raw.get("summary") or "")[:1000] if isinstance(raw, dict) and raw.get("summary") else f"{ok} verified, {bad} not verified"


async def follow_up(session: AsyncSession, audit: Any) -> None:
    """After a check run ends: cards marked meanwhile (they were Waiting with no run) get their own run. Failing quietly; they stay Waiting for the next scheduled run."""
    from gtm.modules.marketing_plan import audits_run

    pending = await session.scalar(select(func.count()).select_from(Card).where(Card.status == "answered", Card.verify_status == WAITING, Card.verify_run_id.is_(None)))
    if not pending:
        return
    try:
        await audits_run.start(session, audit, None)
    except Unprocessable as why:
        await session.rollback()
        logger.info("Answer check follow-up not started: %s", why.detail)
    except Exception:  # noqa: BLE001
        await session.rollback()
        logger.exception("Answer check follow-up failed")


async def weekly_counts(session: AsyncSession, weeks: int = 8) -> AnswerCounts:
    """Answered cards per week (by when they were answered) and how many of them are verified. The control panel reads this; this week first."""
    this = utc_now_naive().date()
    this = this - timedelta(days=this.weekday())
    since = this - timedelta(weeks=weeks - 1)
    week = func.date_trunc("week", Card.answered_at)
    rows = (await session.execute(select(week, Card.verify_status, func.count()).where(Card.status == "answered", Card.answered_at >= since).group_by(week, Card.verify_status))).all()
    grid: dict[Any, dict[str, int]] = {}
    for start, status, count in rows:
        grid.setdefault(start.date(), {})[status or NOT_CHECKED] = count
    out = []
    for i in range(weeks):
        start = this - timedelta(weeks=i)
        g = grid.get(start, {})
        out.append(AnswerWeek(week_start=start, answered=sum(g.values()), verified=g.get(VERIFIED, 0), unverified=g.get(UNVERIFIED, 0), waiting=g.get(WAITING, 0), not_checked=g.get(NOT_CHECKED, 0)))
    return AnswerCounts(weeks=out)
