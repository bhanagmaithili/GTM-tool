"""Approving a whole group at once, and the per-group counts that go with it.

A row is ``eligible`` when it waits, is tied to a real account and carries no blocking flag (accounts_flags, the reasons panel's own flags). Flagged rows are
never bulk-approved; they stay for the one-by-one approve or ignore.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_flags as flags_lib
from gtm.modules.events import accounts_review_state as state
from gtm.modules.events import accounts_service as service
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_review_schemas import EventBulkDone, EventBulkSkipped, EventReviewGroup
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive


async def sorted_pending(session: AsyncSession, event_id: uuid.UUID) -> list[tuple[object, str, list[str]]]:
    """Every waiting row with its group and the keys of its blocking flags (empty: can be approved together). One batch for the whole list."""
    rows = await service.rows_of(session, event_id, (state.PENDING,))
    items = await service.items_of(session, rows)
    facts = await flags_lib.facts_of(session, [r.account_id for r in rows])
    gone = await flags_lib.deleted_ids(session, [r.account_id for r in rows])
    out = []
    for row, item in zip(rows, items, strict=True):
        account = facts.get(row.account_id) if row.account_id else None
        ae_id = row.owner_ae_id or (account.account.assigned_to_id if account else None)
        sdr_id = row.owner_sdr_id or (account.account.sdr_id if account else None)
        found = flags_lib.flags_of(account, suggested_name=item.suggested_name, ae_id=ae_id, sdr_id=sdr_id, account_deleted=row.account_id in gone)
        out.append((row, item.group, [f.key for f in flags_lib.blocking(found)]))
    return out


async def group_counts(session: AsyncSession, event_id: uuid.UUID) -> list[EventReviewGroup]:
    seen = await sorted_pending(session, event_id)
    out = []
    for group in v.GROUPS:
        mine = [s for s in seen if s[1] == group]
        eligible = sum(1 for s in mine if not s[2])
        out.append(EventReviewGroup(group=group, pending=len(mine), eligible=eligible, flagged=len(mine) - eligible))  # type: ignore[arg-type]
    return out


async def approve_group(session: AsyncSession, event_id: uuid.UUID, group: str, expected: int, actor_id: uuid.UUID, comment: str | None) -> EventBulkDone:
    """Approve the eligible waiting rows of one group, one history line each. If the count has moved since the person looked, nothing is approved."""
    await service.event_of(session, event_id)
    seen = await sorted_pending(session, event_id)
    mine = [s for s in seen if s[1] == group]
    ready = [s[0] for s in mine if not s[2]]
    if len(ready) != expected:
        raise Conflict(f"The number that can be approved together changed: {len(ready)} now, not {expected}. Nothing was approved.", eligible=len(ready), expected=expected)
    extra = (comment or "").strip()[:1800]
    note = f"Bulk approved (group {v.GROUP_LABELS.get(group, group)}) {extra}".strip()
    at = utc_now_naive()
    for row in ready:
        state.append(session, row, state.APPROVED, actor_id, at, note)
    await session.commit()
    skipped = [EventBulkSkipped(row=s[0].id, reason=_why(s[2])) for s in mine if s[2]]  # type: ignore[attr-defined]
    return EventBulkDone(approved=len(ready), skipped=skipped)


def _why(keys: list[str]) -> str:
    words = {"account_deleted": "the account was deleted", "unmatched": "not tied to an account", "loose_match": "only a loose-name match", "dnd": "account is do not disturb", "not_a_fit": "account is not a fit", "set_aside": "account is set aside", "hold": "account is on hold", "partner_only": "Partnerships-only account"}
    return ", ".join(dict.fromkeys(words.get(k, k) for k in keys if k not in ("dnd", "not_a_fit") or "set_aside" not in keys))
