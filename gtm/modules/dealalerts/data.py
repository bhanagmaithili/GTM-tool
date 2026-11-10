"""What the engine reads: one snapshot of the Sales workspace, loaded read-only, and what it hands back.

The SELECTs are the v14 mock's, which Data ran against production. They read deals of the Sales workspace by hand (``workspace = 'sales'``) and
the rows that hang off those deals. Nothing is written here."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealalerts.core import BACKFILL, BULK_MEETINGS, DAYS, DELAY_MINUTES, LAST_TOUCH_TYPES, WORKSPACE


@dataclass
class Config:
    crm_url: str
    john_id: Any = None
    rakesh_id: Any = None
    delay: int = DELAY_MINUTES
    stall: dict = field(default_factory=dict)
    separate_ok: tuple = ()
    told: frozenset = frozenset()   # event keys already told: an event is told once


@dataclass
class Outcome:
    conds: list
    render: Callable[[bool], str]
    weekly: str | None
    waiting: list
    stalled: list
    told: list
    needs_owner: list
    date_fixes: list
    duplicates: list
    rechecked: list
    replies_read: int = 0
    replies_kept: int = 0




@dataclass
class Data:
    users: dict
    partner_people: set
    deals: dict
    acts: list
    last_touch: dict
    cal: list
    task_done: dict
    moves: list
    slips: list
    step_actor: dict
    meets: list
    first_meeting: dict
    studio: dict


async def _rows(session: AsyncSession, sql: str, **params: Any) -> list[dict]:
    return [dict(row) for row in (await session.execute(text(sql), params)).mappings().all()]


async def has_column(session: AsyncSession, table: str, column: str) -> bool:
    return bool(await _rows(session, "SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c", t=table, c=column))


async def load(session: AsyncSession, now: datetime) -> Data:
    since = now - timedelta(days=DAYS)
    users = {r["id"]: r for r in await _rows(session, "SELECT id, name, email, role FROM users")}
    # The Partnerships team never shows here (not tagged, not named): given the partner workspace personally and not leading sales.
    partner_people = {r["user_id"] for r in await _rows(session, """SELECT p.user_id FROM user_permissions p JOIN users u ON u.id = p.user_id
                      WHERE p.capability = 'partner_workspace' AND p.allowed AND u.role NOT IN ('ceo', 'sales_head')""")}
    sep = ", d.separate_label" if await has_column(session, "deals", "separate_label") else ""
    deals = {d["id"]: d for d in await _rows(session, f"""SELECT d.id, d.company_id, d.name, d.stage, d.workspace, d.assigned_to_id ae, d.sdr_id, d.close_date, d.next_step, d.next_step_due_at,
             d.next_step_updated_at, d.last_activity_at, d.created_at, d.stage_entered_at, d.revisit_date, d.mql_qualified_at{sep} FROM deals d
             WHERE d.deleted_at IS NULL AND d.pipeline_type = 'deal' AND d.workspace = :ws""", ws=WORKSPACE)}
    acts = await _rows(session, """SELECT deal_id, type, source, metadata->>'event_type' AS event_type, metadata->'needs_answer'->>'answer' AS needs_answer, created_at, created_by_id,
             email_from, email_subject, left(content, 1500) body FROM activities WHERE deal_id IS NOT NULL AND created_at > :since""", since=since - timedelta(days=30))
    # A batch (15 or more deals touched in one minute: an import or a backfill) is not a touch by anybody, and must not make a deal look quiet either.
    last_touch = {r["deal_id"]: r["at"] for r in await _rows(session, """WITH batch AS (SELECT date_trunc('minute', created_at) m FROM activities WHERE deal_id IS NOT NULL GROUP BY 1 HAVING count(DISTINCT deal_id) >= 15)
             SELECT deal_id, max(created_at) at FROM activities WHERE deal_id IS NOT NULL AND type = ANY(:types)
             AND (type NOT IN ('note', 'comment') OR (type = 'note' AND source IN ('manual', 'rep_sheet')) OR (type = 'comment' AND source = 'manual'))
             AND date_trunc('minute', created_at) NOT IN (SELECT m FROM batch) GROUP BY 1""", types=list(LAST_TOUCH_TYPES))}
    cal = await _rows(session, "SELECT deal_id, status, scheduled_at, rep_moved_at, updated_at, we_accepted FROM meetings WHERE deal_id IS NOT NULL AND coalesce(is_internal, false) = false")
    task_done = {}
    if await has_column(session, "tasks", "completed_at") and await has_column(session, "tasks", "entity_id"):
        task_done = {r["deal_id"]: r["at"] for r in await _rows(session, "SELECT entity_id deal_id, max(completed_at) at FROM tasks WHERE entity_type = 'deal' AND entity_id IS NOT NULL AND completed_at IS NOT NULL GROUP BY 1")}
    moves = await _rows(session, "SELECT deal_id, from_stage, to_stage, changed_by_id, changed_at, source FROM deal_stage_history WHERE changed_at > :since AND (source IS NULL OR source <> ALL(:back))", since=since - timedelta(days=30), back=list(BACKFILL))
    slips = await _rows(session, "SELECT row_id deal_id, occurred_at, changes->'close_date'->>'from' f, changes->'close_date'->>'to' t FROM audit_log WHERE table_name = 'deals' AND jsonb_exists(changes::jsonb, 'close_date') AND occurred_at > :since", since=since)
    step_actor = {r["deal_id"]: r["actor_id"] for r in await _rows(session, "SELECT DISTINCT ON (row_id) row_id deal_id, actor_id FROM audit_log WHERE table_name = 'deals' AND jsonb_exists(changes::jsonb, 'next_step') ORDER BY row_id, occurred_at DESC")}
    booked = await _rows(session, "SELECT deal_id, title, scheduled_at, created_at FROM meetings WHERE deal_id IS NOT NULL AND created_at > :since AND scheduled_at >= created_at AND coalesce(is_internal, false) = false", since=since)
    first_meeting = {r["deal_id"]: r["at"] for r in await _rows(session, "SELECT deal_id, min(created_at) at FROM meetings WHERE deal_id IS NOT NULL GROUP BY 1")}
    per_minute: dict = {}
    for m in booked:
        k = m["created_at"].replace(second=0, microsecond=0)
        per_minute[k] = per_minute.get(k, 0) + 1
    meets = [m for m in booked if per_minute[m["created_at"].replace(second=0, microsecond=0)] < BULK_MEETINGS]   # a sync batch, not bookings
    studio = {r["deal_id"]: r for r in await _rows(session, "SELECT (action_payload->>'deal_id')::uuid deal_id, created_at, left(body, 200) body FROM notifications WHERE dedup_key LIKE 'ae\\_alert:%' AND created_at > :since", since=since)}
    return Data(users, partner_people, deals, acts, last_touch, cal, task_done, moves, slips, step_actor, meets, first_meeting, studio)
