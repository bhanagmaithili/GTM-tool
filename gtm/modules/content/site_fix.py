"""A4-3, the Website fix. A Website fix (kind ``site_fix``) can be made from an audit finding, and is closed by the audit when the finding goes away.

* ``create_from_finding`` makes ONE draft piece per open finding (asking again returns the same piece). It is a draft: nothing is sent, posted or published, and it follows the
  site_fix approval chain (the SEO reviewer, then the head: seats an admin fills in Suggested chains) like any piece.
* ``close_for_finding`` / ``on_finding_closed`` close the open piece of a finding that is fixed or dismissed: the piece is kept (status posted, no address), with a ``resolved_by_audit``
  line in its history. It never publishes anything and never deletes. M3's audits may call ``on_finding_closed``; ``sweep_closed`` does the same from the daily runner.
* The audit module is found by name: where it is absent every function here does nothing.
"""
from __future__ import annotations

import importlib
import uuid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import bell
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.site_fix_schemas import FindingBlock
from gtm.platform.types import utc_now_naive

KIND = "site_fix"
CLOSED_BY = ("fixed", "dismissed")
WHY = {"fixed": "A later audit no longer shows this finding, so the fix is closed. It was not published or sent.", "dismissed": "The finding was dismissed in the audit, so the fix is closed. It was not published or sent."}


def _models() -> Any | None:
    """The audit models, found by name (None where the audits are not in this build)."""
    try:
        return importlib.import_module("gtm.modules.marketing_plan.audit_models")
    except ImportError:
        return None


async def finding_row(session: AsyncSession, finding_id: uuid.UUID) -> Any | None:
    models = _models()
    if models is None:
        return None
    try:
        return await session.get(models.FindingRecord, finding_id)
    except Exception:  # noqa: BLE001 - a broken audit table must not break a piece
        return None


def _web(address: str | None) -> str | None:
    """The page address as a web link. The audits keep a finding's page in one normal form without the scheme ('beacon.li/blog/a'): that is read as https."""
    text = (address or "").strip()
    host = text.partition("/")[0]
    if text and "://" not in text and " " not in text and "." in host:
        text = f"https://{text}"
    parts = urlparse(text)
    return text[:2000] if text and parts.scheme in ("http", "https") and parts.netloc else None


async def open_piece(session: AsyncSession, finding_id: uuid.UUID) -> Piece | None:
    return await session.scalar(select(Piece).where(Piece.finding_id == finding_id, Piece.kind == KIND, Piece.status != "posted").limit(1))


async def create_from_finding(session: AsyncSession, finding_id: uuid.UUID, by_id: uuid.UUID | None = None) -> Piece | None:
    """The draft Website fix for an open finding: the existing one when there is one, None when the finding does not exist (or the audits are not here). Does not commit."""
    found = await finding_row(session, finding_id)
    if found is None:
        return None
    existing = await open_piece(session, finding_id)
    if existing is not None or found.status != "open":
        return existing
    now = utc_now_naive()
    from gtm.modules.content import posting  # imported here: posting imports service, which imports this module

    approver = await posting.standing_approver(session, KIND)
    piece = Piece(id=uuid.uuid4(), kind=KIND, title=(found.title or "Website fix")[:300], body=found.detail or "", link=_web(found.asset_ref), channel=found.channel, program=None, status="draft",
                  author_id=by_id, owner_id=by_id, approver_id=approver, finding_id=found.id, created_by_id=by_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(piece)
    await session.flush()
    session.add(Event(piece_id=piece.id, kind="created", by_id=by_id, body="Made from an audit finding.", created_at=now))
    return piece


async def close_for_finding(session: AsyncSession, finding_id: uuid.UUID, why: str = "fixed") -> int:
    """Close the open Website fix of this finding (the piece stays, as posted with no address, and says why). Returns how many were closed. Does not commit; never publishes."""
    rows = list((await session.scalars(select(Piece).where(Piece.finding_id == finding_id, Piece.kind == KIND, Piece.status != "posted"))).all())
    now = utc_now_naive()
    for piece in rows:
        piece.status, piece.posted_at, piece.owner_id, piece.updated_at = "posted", now, None, now
        await bell.clear_make_live(session, piece)
        session.add(Event(piece_id=piece.id, kind="resolved_by_audit", by_id=None, body=WHY.get(why, WHY["fixed"]), created_at=now))
    return len(rows)


async def on_finding_closed(session: AsyncSession, finding_id: uuid.UUID, why: str = "fixed") -> int:
    """For the audits to call when a finding is closed (M3). Same as ``close_for_finding``; never raises."""
    try:
        return await close_for_finding(session, finding_id, why if why in CLOSED_BY else "fixed")
    except Exception:  # noqa: BLE001 - a callback from the audits must not break them
        return 0


async def sweep_closed(session: AsyncSession) -> int:
    """From the daily runner: close each open Website fix whose finding is no longer open. Where the audits are absent, nothing happens."""
    models = _models()
    if models is None:
        return 0
    try:
        ids = list(await session.scalars(select(Piece.finding_id).where(Piece.kind == KIND, Piece.status != "posted", Piece.finding_id.is_not(None))))
        closed = 0
        for fid in set(ids):
            found = await session.get(models.FindingRecord, fid)
            closed += await close_for_finding(session, fid, found.status) if found is not None and found.status in CLOSED_BY else 0
        return closed
    except Exception:  # noqa: BLE001
        return 0


async def block(session: AsyncSession, piece: Piece) -> FindingBlock | None:
    """What a Website fix shows about its finding. Empty for every other piece (and for a fix whose finding is gone)."""
    if piece.finding_id is None or piece.kind != KIND:
        return None
    found = await finding_row(session, piece.finding_id)
    resolved = bool(await session.scalar(select(Event.id).where(Event.piece_id == piece.id, Event.kind == "resolved_by_audit").limit(1)))
    if found is None:
        return FindingBlock(id=piece.finding_id, title=piece.title, detail=None, url=_web(piece.link), status="unknown", severity=None, resolved_by_audit=resolved)
    return FindingBlock(id=found.id, title=found.title, detail=found.detail, url=_web(found.asset_ref), status=found.status if found.status in ("open", "fixed", "dismissed") else "unknown", severity=found.severity, resolved_by_audit=resolved)
