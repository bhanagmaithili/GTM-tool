"""The owners an import file names (Rakesh, 25 Nov 2026): approving an imported row puts the account with its AE and SDR, as Assign AE and Assign SDR would.

The SDR has been on the row since the import (the same place Assign SDR keeps it). The AE was kept in the row's research, and is assigned here, right after the approval, by the same
assignment Annie's Assign AE runs: the account, its owner and what follows (prospecting, a campaign for Partnerships) all come from that one path. If it can't be done (the AE is
on the other side, a Partnerships row has no SDR, a prospect is waiting), nothing half-happens: the row stays in the backlog with the SDR and a note saying why.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import backlog, import_accounts
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable

log = logging.getLogger(__name__)
_a = SourcingAccountRecord


async def _note(session: AsyncSession, row_id: uuid.UUID, why: str, now: datetime) -> None:
    row = await session.get(_a, row_id)
    if row is None:
        return
    row.routing_notes = [*(row.routing_notes or []), {"reason": f"The AE from the import file wasn't applied: {why}", "routed_from": "account_import", "at": now.isoformat()}]
    await session.commit()


async def apply(session: AsyncSession, actor: Actor, allowed: set[str], ids: list[uuid.UUID], now: datetime) -> int:
    """Assign the AE named in the file to each imported row that was just approved. Returns how many were assigned. Never raises: a row it can't do stays in the backlog."""
    rows = (await session.execute(select(_a.id, _a.research).where(_a.id.in_(ids), _a.channel == import_accounts.CHANNEL, _a.status.in_(UNASSIGNED_STATUSES)))).all()
    assigned = 0
    for row_id, research in rows:
        ae = (research or {}).get("import_ae_id")
        if not ae:
            continue
        why = None
        try:
            outcome = await backlog.assign(session, actor, allowed, [row_id], uuid.UUID(ae), now, anyway=True)
            why = outcome.skipped[0]["reason"] if outcome.skipped else None
            assigned += 0 if why else 1
        except (Conflict, Unprocessable, ValueError) as error:
            await session.rollback()
            why = str(error)
        except Exception:  # noqa: BLE001 - the approval already happened and must stand
            log.exception("import row %s: assigning its AE failed", row_id)
            await session.rollback()
            why = "something went wrong; assign it from the backlog"
        if why:
            await _note(session, row_id, why, now)
    return assigned
