"""What a rep's Watchtower says about itself (Rakesh, 5 Nov: the next pause must be explainable).

Only words are kept: the page type, a result and a short detail, each a plain token (letters, digits, - _ . /), and the detail with
addresses and anything past 120 characters cut. Message and post content never reaches the table. Thirty days, at most 200 events a
rep an hour, and 200 a call (more are ignored, never a refusal: the batch is trimmed).
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import intake_log, settings as send_settings, stats24
from gtm.modules.linkedin_send.models import LinkedInWatchtowerDiagRecord
from gtm.modules.linkedin_send.schemas import DiagBody, DiagEvent, DiagLine, DiagResult
from gtm.modules.linkedin_send.versions import number_of

_d = LinkedInWatchtowerDiagRecord
KEEP = timedelta(days=30)
PER_HOUR = 200
MAX_DETAIL = 120
SHOWN = 10
_WORD = re.compile(r"^[a-z0-9][a-z0-9_./-]{0,39}$")
_ADDRESS = re.compile(r"https?://\S+|www\.\S+|\S+@\S+|linkedin\.com/\S+", re.IGNORECASE)


def word(value: object, limit: int = 40) -> str | None:
    """A plain token, lower-cased, or nothing: anything with spaces or odd characters could be content."""
    text = str(value).strip().lower() if value is not None else ""
    return text[:limit] if text and _WORD.match(text[:limit]) else None


def short(value: str | None) -> str | None:
    """A few words of detail: addresses taken out, whitespace squeezed, cut at 120 characters."""
    text = " ".join(_ADDRESS.sub("", value or "").split())
    return text[:MAX_DETAIL] or None


def clean(event: DiagEvent, at: datetime) -> dict[str, object]:
    return {"kind": word(event.kind) or "other", "page": word(event.page), "result": word(event.result), "detail": short(event.detail), "v": word(event.v, 16), "at": at}


async def take_in(session: AsyncSession, rep_id: uuid.UUID, body: DiagBody, when_of, now: datetime, *, stats: str | None = None) -> DiagResult:
    """Keeps this rep's events up to the hourly cap, and the version Watchtower says it is."""
    rep = await send_settings.rep_of(session, rep_id)
    version = number_of(body.version) if body.version else None
    rep.watchtower_seen_at = now
    stats24.note(rep, stats, now)
    if version:
        rep.watchtower_version = version[:16]
    used = int(await session.scalar(select(func.count()).select_from(_d).where(_d.rep_user_id == rep_id, _d.created_at >= now - timedelta(hours=1))) or 0)
    room = max(PER_HOUR - used, 0)
    taken = body.events[:room]
    for event in taken:
        session.add(_d(id=uuid.uuid4(), rep_user_id=rep_id, version=version, created_at=now, **clean(event, when_of(event.at, now))))
    await session.execute(delete(_d).where(_d.rep_user_id == rep_id, _d.created_at < now - KEEP))
    await intake_log.record(session, rep_id, version or rep.last_client, "diag", [intake_log.Row({key: value for key, value in clean(event, now).items() if key != "at" and value is not None}, intake_log.IGNORED, "recorded", None, "event") for event in taken])
    await session.commit()
    return DiagResult(received=len(body.events), kept=len(taken), refused=len(body.events) - len(taken))


def log(session: AsyncSession, rep_id: uuid.UUID, kind: str, page: str | None, result: str, detail: str | None, version: str | None, now: datetime) -> None:
    """One event the CRM itself noticed about this rep's Watchtower (a refused ack), in the same table and words as what Watchtower sends."""
    session.add(_d(id=uuid.uuid4(), rep_user_id=rep_id, at=now, kind=word(kind) or "other", page=word(page), result=word(result), detail=short(detail), v=None, version=word(version, 16), created_at=now))


async def purge(session: AsyncSession, now: datetime) -> int:
    """Thirty days, for every rep: the nightly job."""
    removed = await session.execute(delete(_d).where(_d.created_at < now - KEEP))
    await session.commit()
    return removed.rowcount or 0


async def recent(session: AsyncSession, rep_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[DiagLine]]:
    """Each rep's last ten events, newest first."""
    if not rep_ids:
        return {}
    ranked = select(_d, func.row_number().over(partition_by=_d.rep_user_id, order_by=_d.at.desc()).label("n")).where(_d.rep_user_id.in_(rep_ids)).subquery()
    rows = (await session.execute(select(ranked).where(ranked.c.n <= SHOWN).order_by(ranked.c.rep_user_id, ranked.c.at.desc()))).all()
    found: dict[uuid.UUID, list[DiagLine]] = {}
    for row in rows:
        found.setdefault(row.rep_user_id, []).append(DiagLine(at=row.at, kind=row.kind, page=row.page, result=row.result, detail=row.detail, v=row.v))
    return found
