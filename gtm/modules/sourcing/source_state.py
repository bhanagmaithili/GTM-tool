"""Where each source has got to, sent in a research run and moved by its result (source-state spec v1, 10 Nov; plan in /data/handover/sourcing-source-state-crm-plan.md).

The CRM is the only writer. A run is sent ``source_state``: the run's motion's enabled sources that are not exhausted, the ones read longest ago first, at most
MAX_ROWS and under BYTE_BUDGET, so it can't grow with the CRM. A run that succeeds returns ``source_results`` and each source it names moves on; a run that failed, timed out,
is a test, was already taken in, or came back without the key moves nothing. Studio can't make a source: an id the CRM doesn't have is ignored.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.source_models import CHANNELS, MOTIONS, STATUSES, SourcingSourceRecord
from gtm.modules.sourcing.vocabulary import PARTNER_SLOT, RESEARCH_SLOT
from gtm.platform.errors import Unprocessable

MAX_ROWS = 40
BYTE_BUDGET = 16 * 1024
MAX_URL, MAX_PARAMS_BYTES = 500, 1024
MAX_PAGE, MAX_COUNT = 10_000, 100_000
EMPTY_STREAK_LIMIT = 3
RETRY_AFTER = timedelta(days=30)
SLOTS = (RESEARCH_SLOT, PARTNER_SLOT)
_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,79}$")
_s = SourcingSourceRecord
# The CRM's own note on how a row was checked: for people, not for the run, and the biggest free text in a row.
NOT_SENT = frozenset({"verified"})


def _params_of(source: SourcingSourceRecord) -> dict[str, Any]:
    """Always a JSON object: Studio ignores include_domains, keywords, days and page_size when params arrives as a string."""
    found = source.params
    if isinstance(found, str):
        try:
            found = json.loads(found)
        except ValueError:
            found = {}
    return {key: value for key, value in (found if isinstance(found, dict) else {}).items() if key not in NOT_SENT}


def row_for_run(source: SourcingSourceRecord) -> dict[str, Any]:
    """One source as the run is told it, the spec's keys."""
    return {
        "source_id": source.source_id, "channel": source.channel, "name": source.name, "url_or_query": source.url_or_query, "geo": source.geo, "params": _params_of(source),
        "next_page": source.next_page, "total_pages": source.total_pages, "last_mined_at": source.last_mined_at.date().isoformat() if source.last_mined_at else None,
        "last_new_count": source.last_new_count, "empty_streak": source.empty_streak,
    }  # fmt: skip


async def enabled(session: AsyncSession) -> bool:
    return bool((await sourcing_settings.load(session)).source_state_on)


def _ready(motion: str, today: date):
    return select(_s).where(_s.motion == motion, _s.enabled.is_(True), or_(_s.exhausted.is_(False), _s.exhausted_until <= today)).order_by(_s.last_mined_at.asc().nulls_first(), _s.priority, _s.source_id)


# Which channel goes first when none has been read more recently than another. The production planner takes only the first four sources of a run (Studio, 11 Nov),
# so these go first and the rest follow.
CHANNEL_ORDER = ("g2_gartner", "hiring", "marketplace", "lookalike", "conference", "page_list", "tech_list", "feed", "tracxn", "yc")


def _channel_turns(sources: list[SourcingSourceRecord]) -> list[SourcingSourceRecord]:
    """Each channel keeps its own order (read longest ago, then priority, then id) and the channels take turns, so a long run of one kind can't use up the budget (11 Nov: 24 conferences and 4 page lists, nothing else).

    The channel read least recently goes first in each round (one never read at all before any that was), and ties go by CHANNEL_ORDER. So the first four rows are four
    different channels, and the ones read today go to the back tomorrow: every channel is mined over the days.
    """
    by_channel: dict[str, list[SourcingSourceRecord]] = {}
    for source in sources:
        by_channel.setdefault(source.channel, []).append(source)

    def touched(rows: list[SourcingSourceRecord]) -> datetime:
        return max((row.last_mined_at for row in rows if row.last_mined_at is not None), default=datetime.min)

    order = {name: place for place, name in enumerate(CHANNEL_ORDER)}
    queues = sorted(by_channel.values(), key=lambda rows: (touched(rows), order.get(rows[0].channel, len(order)), rows[0].channel))
    turns: list[SourcingSourceRecord] = []
    for position in range(max((len(rows) for rows in queues), default=0)):
        turns.extend(rows[position] for rows in queues if position < len(rows))
    return turns


async def payload_rows(session: AsyncSession, motion: str, today: date) -> list[dict[str, Any]]:
    """The rows a run of this motion is told about, within the row and byte limits: every channel in turn, each from its longest-unread end."""
    out: list[dict[str, Any]] = []
    size = 2
    for source in _channel_turns((await session.scalars(_ready(motion, today))).all()):
        if len(out) >= MAX_ROWS:
            break
        row = row_for_run(source)
        cost = len(json.dumps(row, default=str)) + (2 if out else 0)  # the list as the request sends it: ", " between rows, "[" and "]" around
        if size + cost > BYTE_BUDGET:
            continue  # a long row doesn't stop a shorter one after it
        size += cost
        out.append(row)
    return out


async def payload_key(session: AsyncSession, run: StudioRunRecord, today: date) -> dict[str, Any]:
    """``{"source_state": [...]}`` for a research run when an admin has turned the sending on, else nothing."""
    if run.job_slot not in SLOTS or not run.motion or not await enabled(session):
        return {}
    return {"source_state": await payload_rows(session, run.motion, today)}


def _int(value: Any, high: int, low: int = 0) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return min(max(number, low), high)


def _fold(items: list[Any]) -> dict[str, dict[str, Any]]:
    """One entry per source id: pages together, counts added, the later row's status and error."""
    folded: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("source_id"), str):
            continue
        pages = {page for page in (_int(value, MAX_PAGE, 1) for value in (item.get("pages_read") if isinstance(item.get("pages_read"), list) else [])) if page is not None}
        found = folded.setdefault(item["source_id"], {"pages": set(), "new": 0, "seen": 0, "status": None, "error": None})
        found["pages"] |= pages
        found["new"] += _int(item.get("new_count"), MAX_COUNT) or 0
        found["seen"] += _int(item.get("seen_count"), MAX_COUNT) or 0
        found["status"], found["error"] = (item.get("status") if item.get("status") in STATUSES else "ok"), (str(item["error"])[:300] if item.get("error") else None)
    return folded


async def apply_results(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any] | None, now: datetime) -> None:
    """Move the sources a succeeded research run reports on. The caller has already checked the run succeeded and wasn't taken in before."""
    if run.is_test or run.job_slot not in SLOTS or (run.request or {}).get("migration_job") or not await enabled(session):
        return
    results = (output or {}).get("source_results")
    if not isinstance(results, list):
        run.counts = {**(run.counts or {}), "source_results_missing": True}
        return
    today = now.date()
    folded = _fold(results)
    sources = {source.source_id: source for source in (await session.scalars(select(_s).where(_s.source_id.in_(list(folded))))).all()} if folded else {}
    applied = 0
    for source_id, found in folded.items():
        source = sources.get(source_id)
        if source is None or source.last_run_id == run.id:
            continue
        applied += 1
        source.last_run_id, source.last_status, source.updated_at = run.id, found["status"], now
        if found["status"] in ("error", "blocked"):
            # Nothing was read: the cursor and the last-read time stay, so it is tried again, and the streak says how long it has failed.
            source.last_error, source.error_streak = found["error"], (source.error_streak or 0) + 1
            continue
        source.last_error, source.error_streak = None, 0
        source.last_mined_at, source.last_seen_count, source.last_new_count = now, found["seen"], found["new"]
        source.empty_streak = 0 if found["new"] > 0 else (source.empty_streak or 0) + 1
        if found["pages"]:
            following = max(found["pages"]) + 1
            if source.total_pages and following > source.total_pages:
                # Read to the end: start again from the top in a month, because lists grow.
                following, source.exhausted, source.exhausted_until = 1, True, today + RETRY_AFTER
            source.next_page = following
        if source.empty_streak >= EMPTY_STREAK_LIMIT:
            source.exhausted, source.exhausted_until = True, today + RETRY_AFTER
    run.counts = {**(run.counts or {}), "source_results_applied": applied, "source_results_unknown": len(folded) - len(sources)}


async def clear_expired(session: AsyncSession, today: date) -> int:
    """A source whose month is up is read again."""
    done = await session.execute(update(_s).where(_s.exhausted.is_(True), _s.exhausted_until <= today).values(exhausted=False))
    return int(done.rowcount or 0)


def check_fields(*, source_id: str | None = None, channel: str | None = None, motion: str | None = None, url_or_query: str | None = None, params: dict[str, Any] | None = None) -> None:
    """What a row may hold: the limits that keep a run's source_state small."""
    if source_id is not None and not _ID.match(source_id):
        raise Unprocessable("A source id is 2 to 80 lower-case letters, digits, dots, dashes or underscores.")
    if channel is not None and channel not in CHANNELS:
        raise Unprocessable(f"The channel is one of {', '.join(CHANNELS)}.")
    if motion is not None and motion not in MOTIONS:
        raise Unprocessable(f"The motion is one of {', '.join(MOTIONS)}.")
    if url_or_query is not None and not (1 <= len(url_or_query.strip()) <= MAX_URL):
        raise Unprocessable(f"The address or query needs 1 to {MAX_URL} characters.")
    if params is not None and len(json.dumps(params)) > MAX_PARAMS_BYTES:
        raise Unprocessable(f"The extra settings can't be over {MAX_PARAMS_BYTES} bytes.")
