"""Zippy write actions: propose first, apply only after the user confirms.

Zippy's tools read untrusted text — email threads, Drive files, meeting
transcripts — and a prompt-injected instruction in any of them could make the
model call ``update_deal`` or ``create_task``. Those tools used to write
immediately; the "ask the user first" rule lived only in the system prompt.
Now they only build a *pending action*: an artifact stored on the assistant
message with ``status: "pending"``. Nothing is written until the user presses
Confirm in the chat, which calls POST /zippy/messages/{id}/actions/{id}/confirm
and lands here.

Applying mirrors the normal API rather than Zippy's old shortcut:

* deal updates follow PUT /deals/{id} and PATCH /deals/{id}/stage in
  app/api/v1/endpoints/deals.py — text normalisation, the default next-step
  due date, a ``stage_change`` activity + stage-history row + stage milestone
  (changed_by = the confirming user), the close-reason rules for closed
  stages, the demo-scheduled meeting-booked backfill, the ``field_change`` /
  ``demo_rescheduled`` activities, and the board broadcast. The stage-change
  alert email is sent by the confirm endpoint (it needs BackgroundTasks).
* task creation follows POST /tasks — title rules, a live (not soft-deleted)
  linked record, ``task_type``/``source`` "manual", assigned to the confirming
  user.

Soft-deleted deals and accounts are never proposed or applied.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.meeting import to_naive_utc
from app.models.task import TASK_PRIORITIES, Task

logger = logging.getLogger(__name__)

PENDING_ACTION_TYPE = "pending_action"
KIND_DEAL_UPDATE = "deal_update"
KIND_TASK_CREATE = "task_create"

STATUS_PENDING = "pending"
STATUS_APPLYING = "applying"
STATUS_APPLIED = "applied"
STATUS_CANCELLED = "cancelled"
STATUS_FAILED = "failed"

# A confirm that crashed mid-apply leaves "applying"; after this long the card
# may be confirmed again instead of being stuck forever.
STALE_CLAIM = timedelta(minutes=5)

DEAL_FIELD_LABELS = {
    "next_step": "Next Step",
    "next_step_due_at": "Next Step Due",
    "stage": "Stage",
    "close_reason": "Close Reason",
    "value": "Deal Value",
    "close_date_est": "Close Date",
    "description": "Description",
    "tags": "Tags",
}

_CLOSED_STAGES = frozenset({"closed_won", "closed_lost", "not_a_fit", "cold", "on_hold"})


class ActionError(Exception):
    """A user-facing reason the action can't be proposed or applied."""


# ── helpers ───────────────────────────────────────────────────────────────────


def _parse_uuid(value: Any, label: str) -> UUID:
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise ActionError(f"{label} is not a valid id.") from None


def _parse_datetime(value: Any, label: str) -> datetime:
    """ISO string → naive UTC (an offset in the string is honoured)."""
    try:
        parsed = to_naive_utc(str(value))
    except ValueError:
        raise ActionError(f"{label} must be an ISO date/time like 2026-06-08T09:00:00+05:30.") from None
    if parsed is None:
        raise ActionError(f"{label} is missing.")
    return parsed


def _normalize_text(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def _default_next_step_due(now: datetime) -> datetime:
    """3 business days out at 09:00 — mirrors deals.py so Zippy-set next steps
    get the same reminder target as ones typed into the drawer."""
    d = now
    added = 0
    while added < 3:
        d += timedelta(days=1)
        if d.weekday() < 5:
            added += 1
    return d.replace(hour=9, minute=0, second=0, microsecond=0)


def _summarize_text_change(label: str, value: Optional[str]) -> str:
    if not value:
        return f"{label} cleared"
    compact = " ".join(value.split())
    preview = compact if len(compact) <= 120 else f"{compact[:117]}..."
    return f"{label} updated: {preview}"


def _new_action(kind: str, **fields: Any) -> dict:
    return {
        "type": PENDING_ACTION_TYPE,
        "action_id": str(uuid4()),
        "kind": kind,
        "status": STATUS_PENDING,
        "created_at": datetime.utcnow().isoformat(),
        **fields,
    }


async def _live_deal(session: AsyncSession, deal_id: UUID, user=None) -> Optional[Deal]:
    """The deal unless soft-deleted. With the confirming user, through the
    same visibility boundary the deals API uses; at proposal time (the model
    picked the id, no user object) through the labelled system query."""
    from app.repositories.deal import DealRepository
    from app.repositories.visibility import unscoped_for_background_job

    if user is not None:
        stmt = DealRepository.visible_to(user)
    else:
        stmt = unscoped_for_background_job(
            Deal, "Zippy proposal; re-checked against the confirming user when applied"
        ).where(Deal.deleted_at.is_(None))
    return (await session.execute(stmt.where(Deal.id == deal_id))).scalar_one_or_none()


# ── deal updates ──────────────────────────────────────────────────────────────


async def propose_deal_update(session: AsyncSession, args: dict) -> dict:
    """Validate an update_deal call and return a pending action (writes nothing)."""
    from app.services.deal_stage_history import CLOSE_REASONS, REASON_REQUIRED_STAGES
    from app.services.deal_stages import resolve_valid_deal_stage

    deal_id = _parse_uuid(args.get("deal_id"), "deal_id")
    deal = await _live_deal(session, deal_id)
    if deal is None:
        raise ActionError("That deal doesn't exist or was deleted. Use find_deal to get its id.")

    payload: dict[str, Any] = {}
    changes: list[dict[str, Any]] = []

    def change(field: str, old: Any, new: Any) -> None:
        changes.append({"field": field, "label": DEAL_FIELD_LABELS[field], "from": old, "value": new})

    if args.get("next_step") is not None:
        payload["next_step"] = _normalize_text(args.get("next_step"))
        change("next_step", deal.next_step, payload["next_step"])
    if args.get("next_step_due_at"):
        due = _parse_datetime(args["next_step_due_at"], "next_step_due_at")
        payload["next_step_due_at"] = due.isoformat()
        change("next_step_due_at", deal.next_step_due_at.isoformat() if deal.next_step_due_at else None, due.isoformat())
    if args.get("stage"):
        stage = await resolve_valid_deal_stage(session, args.get("stage"))
        if stage is None:
            raise ActionError(f"'{args.get('stage')}' is not one of this workspace's deal stages.")
        if stage != deal.stage:
            payload["stage"] = stage
            change("stage", deal.stage, stage)
            reason = _normalize_text(args.get("close_reason"))
            if stage in _CLOSED_STAGES:
                if reason is not None and reason not in CLOSE_REASONS:
                    raise ActionError(f"close_reason must be one of: {', '.join(CLOSE_REASONS)}.")
                if stage in REASON_REQUIRED_STAGES and reason is None:
                    raise ActionError(
                        f"Moving a deal to {stage} needs a close_reason "
                        f"({', '.join(CLOSE_REASONS)}). Ask the user which one."
                    )
                if reason:
                    payload["close_reason"] = reason
                    payload["close_reason_detail"] = _normalize_text(args.get("close_reason_detail"))
                    change("close_reason", None, reason)
    if args.get("value") is not None:
        try:
            value = Decimal(str(args["value"]))
        except (InvalidOperation, ValueError):
            raise ActionError("value must be a number.") from None
        if value < 0:
            raise ActionError("value can't be negative.")
        payload["value"] = str(value)
        change("value", str(deal.value) if deal.value is not None else None, str(value))
    if args.get("close_date_est"):
        try:
            close_date = date.fromisoformat(str(args["close_date_est"])[:10])
        except ValueError:
            raise ActionError("close_date_est must be a date like 2026-06-30.") from None
        payload["close_date_est"] = close_date.isoformat()
        change("close_date_est", deal.close_date_est.isoformat() if deal.close_date_est else None, close_date.isoformat())
    if args.get("description") is not None:
        payload["description"] = _normalize_text(args.get("description"))
        change("description", deal.description, payload["description"])
    if args.get("tags") is not None:
        tags = [str(t).strip() for t in (args.get("tags") or []) if str(t).strip()]
        payload["tags"] = tags
        change("tags", list(deal.tags or []), tags)

    if not payload:
        raise ActionError("No fields to change were given.")

    company_name = ""
    if deal.company_id:
        company = await session.get(Company, deal.company_id)
        company_name = company.name if company else ""
    return _new_action(
        KIND_DEAL_UPDATE,
        deal_id=str(deal.id),
        deal_name=deal.name,
        company_name=company_name,
        changes=changes,
        payload=payload,
    )


async def apply_deal_update(session: AsyncSession, *, user, action: dict) -> dict:
    """Write a confirmed deal update the way the deals API does. Commits."""
    from app.repositories.deal import DealRepository
    from app.services.company_stage_milestones import record_deal_stage_milestone
    from app.services.deal_stage_history import CLOSE_REASONS, REASON_REQUIRED_STAGES, record_stage_transition
    from app.services.deal_stages import resolve_valid_deal_stage
    from app.services.realtime import broadcaster

    deal_id = _parse_uuid(action.get("deal_id"), "deal_id")
    deal = await _live_deal(session, deal_id, user)
    if deal is None:
        raise ActionError("This deal no longer exists.")
    payload = dict(action.get("payload") or {})
    now = datetime.utcnow()
    update_data: dict[str, Any] = {}
    changes: list[str] = []

    previous_stage = deal.stage
    new_stage: Optional[str] = None
    if payload.get("stage"):
        # Re-validate: the stage list may have changed since the proposal.
        new_stage = await resolve_valid_deal_stage(session, payload["stage"])
        if new_stage is None:
            raise ActionError(f"'{payload['stage']}' is no longer a valid stage.")
        if new_stage == previous_stage:
            new_stage = None
    close_reason = payload.get("close_reason")
    if new_stage in REASON_REQUIRED_STAGES and close_reason not in CLOSE_REASONS:
        raise ActionError(f"Moving a deal to {new_stage} needs a close reason.")
    if new_stage:
        from gtm.modules.meddpicc import readiness

        gates = await readiness.load(session)
        if short := readiness.shortfalls(deal.qualification, gates, previous_stage, new_stage):
            raise ActionError(f"{gates.label(new_stage)} needs more MEDDPICC first: {'; '.join(item.problem() for item in short)}. Update it on the deal, or move it from the deal page to ask the Head of Sales.")

    if "next_step" in payload:
        next_step = _normalize_text(payload.get("next_step"))
        update_data["next_step"] = next_step
        if next_step and "next_step_due_at" not in payload and deal.next_step_due_at is None:
            update_data["next_step_due_at"] = _default_next_step_due(now)
        if next_step != _normalize_text(deal.next_step):
            changes.append(_summarize_text_change("Next step", next_step))
            update_data["next_step_updated_at"] = now
    if payload.get("next_step_due_at"):
        update_data["next_step_due_at"] = _parse_datetime(payload["next_step_due_at"], "next_step_due_at")
    if payload.get("value") is not None:
        value = Decimal(str(payload["value"]))
        if value != deal.value:
            changes.append(f"Amount changed to ${value}")
        update_data["value"] = value
    close_date_rescheduled = False
    if payload.get("close_date_est"):
        close_date = date.fromisoformat(payload["close_date_est"])
        old_close = deal.close_date_est
        if old_close != close_date:
            close_date_rescheduled = old_close is not None and deal.stage == "demo_scheduled"
            if not close_date_rescheduled:
                if old_close:
                    changes.append(f"Close date changed from {old_close.isoformat()} to {close_date.isoformat()}")
                else:
                    changes.append(f"Close date set to {close_date.isoformat()}")
        update_data["close_date_est"] = close_date
    if "description" in payload:
        description = _normalize_text(payload.get("description"))
        if description != _normalize_text(deal.description):
            changes.append(_summarize_text_change("Description", description))
        update_data["description"] = description
    if "tags" in payload:
        update_data["tags"] = list(payload.get("tags") or [])

    # Audit rows before repo.update (which commits) so the deal row and its
    # history land in one transaction — same ordering as the deals API.
    if new_stage:
        update_data["stage"] = new_stage
        update_data["stage_entered_at"] = now
        update_data["days_in_stage"] = 0
        if new_stage in _CLOSED_STAGES and close_reason:
            qualification = dict(deal.qualification or {})
            qualification["close_reason"] = close_reason
            qualification["close_reason_detail"] = payload.get("close_reason_detail")
            qualification["close_outcome"] = "won" if new_stage == "closed_won" else "on_hold" if new_stage == "on_hold" else "lost"
            qualification["closed_reason_at"] = now.isoformat()
            update_data["qualification"] = qualification
        session.add(
            Activity(
                deal_id=deal.id,
                type="stage_change",
                source="system",
                # Exact wording matters: company_stage_milestones parses it.
                content=f"Stage moved from {previous_stage} to {new_stage}",
                created_by_id=user.id,
            )
        )
        await record_stage_transition(
            session,
            deal_id=deal.id,
            from_stage=previous_stage,
            to_stage=new_stage,
            changed_by_id=user.id,
            source="zippy",
            changed_at=now,
            reason=close_reason if new_stage in _CLOSED_STAGES else None,
        )
    if changes:
        session.add(
            Activity(
                deal_id=deal.id,
                type="field_change",
                source="system",
                content="; ".join(changes) + " (via Zippy)",
                created_by_id=user.id,
            )
        )
    if close_date_rescheduled:
        session.add(
            Activity(
                deal_id=deal.id,
                type="demo_rescheduled",
                source="system",
                content=f"Demo rescheduled to {update_data['close_date_est']}",
                created_by_id=user.id,
            )
        )

    update_data["updated_at"] = now
    updated = await DealRepository(session).update(deal, update_data)

    if new_stage:
        await record_deal_stage_milestone(
            session,
            deal=updated,
            stage=new_stage,
            reached_at=updated.stage_entered_at or now,
            source="zippy",
        )
        if new_stage == "demo_scheduled" and updated.company_id:
            try:
                from app.services.disposition_effects import backfill_orphaned_meeting_booked_calls

                await backfill_orphaned_meeting_booked_calls(
                    session, company_id=updated.company_id, deal_id=updated.id, deal_created_at=now,
                )
            except Exception:
                logger.exception("zippy deal update: meeting-booked call backfill failed for %s", updated.id)
        await session.commit()

    broadcaster.publish_deal_change(
        "deal.stage_changed" if new_stage else "deal.updated", str(updated.id), updated.stage
    )
    summary = [c["label"] + " → " + _display(c.get("value")) for c in action.get("changes") or []]
    return {
        "deal_id": str(updated.id),
        "deal_name": updated.name,
        "changes": summary,
        "stage_changed": bool(new_stage),
        "from_stage": previous_stage if new_stage else None,
        "to_stage": new_stage,
        "deal_link": f"/deals/{updated.id}",
    }


def _display(value: Any) -> str:
    if value is None or value == "":
        return "(cleared)"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "(none)"
    return str(value)


# ── task creation ─────────────────────────────────────────────────────────────


def _normalize_task_title(title: Any) -> str:
    """Same rules as POST /tasks."""
    cleaned = str(title or "").strip()
    if len(cleaned) < 3:
        raise ActionError("Task title must be at least 3 characters.")
    if re.fullmatch(r"[\d\s.,_-]+", cleaned):
        raise ActionError("Task title must describe the work, not just a number.")
    return cleaned


async def _live_entity_name(
    session: AsyncSession, entity_type: str, entity_id: UUID, user=None
) -> Optional[str]:
    from app.repositories.company import CompanyRepository
    from app.repositories.visibility import unscoped_for_background_job

    if entity_type == "deal":
        deal = await _live_deal(session, entity_id, user)
        return deal.name if deal else None
    if entity_type == "company":
        if user is not None:
            stmt = CompanyRepository.visible_to(user, include_disabled=True)
        else:
            stmt = unscoped_for_background_job(
                Company, "Zippy proposal; re-checked against the confirming user when applied"
            ).where(Company.deleted_at.is_(None))
        company = (await session.execute(stmt.where(Company.id == entity_id))).scalar_one_or_none()
        return company.name if company else None
    contact = await session.get(Contact, entity_id)
    return f"{contact.first_name or ''} {contact.last_name or ''}".strip() if contact else None


def _auto_priority(due_at: Optional[datetime], requested: Any, now: datetime) -> str:
    """Within 24h → high, 24–48h → medium, beyond → low (Zippy's existing rule)."""
    if due_at:
        hours = (due_at - now).total_seconds() / 3600
        if hours <= 24:
            return "high"
        if hours <= 48:
            return "medium"
        return "low"
    priority = str(requested or "medium").lower()
    return priority if priority in TASK_PRIORITIES else "medium"


async def propose_task_create(session: AsyncSession, args: dict) -> dict:
    """Validate a create_task call and return a pending action (writes nothing)."""
    title = _normalize_task_title(args.get("title"))
    entity_type = str(args.get("entity_type") or "")
    if entity_type not in ("deal", "contact", "company"):
        raise ActionError("entity_type must be deal, contact, or company.")
    entity_id = _parse_uuid(args.get("entity_id"), "entity_id")
    entity_name = await _live_entity_name(session, entity_type, entity_id)
    if entity_name is None:
        raise ActionError(f"That {entity_type} doesn't exist or was deleted. Use find_entity_for_task first.")
    due_at = _parse_datetime(args["due_at"], "due_at") if args.get("due_at") else None
    priority = _auto_priority(due_at, args.get("priority"), datetime.utcnow())
    return _new_action(
        KIND_TASK_CREATE,
        title=title,
        entity_type=entity_type,
        entity_id=str(entity_id),
        entity_name=entity_name,
        due_at=due_at.isoformat() if due_at else None,
        priority=priority,
        description=_normalize_text(args.get("description")),
    )


async def apply_task_create(session: AsyncSession, *, user, action: dict) -> dict:
    """Create a confirmed task the way POST /tasks does. Commits."""
    title = _normalize_task_title(action.get("title"))
    entity_type = str(action.get("entity_type") or "")
    if entity_type not in ("deal", "contact", "company"):
        raise ActionError("entity_type must be deal, contact, or company.")
    entity_id = _parse_uuid(action.get("entity_id"), "entity_id")
    if await _live_entity_name(session, entity_type, entity_id, user) is None:
        raise ActionError(f"This {entity_type} no longer exists.")
    due_at = _parse_datetime(action["due_at"], "due_at") if action.get("due_at") else None
    priority = action.get("priority") if action.get("priority") in TASK_PRIORITIES else "medium"
    task = Task(
        entity_type=entity_type,
        entity_id=entity_id,
        task_type="manual",
        title=title,
        description=action.get("description") or None,
        priority=priority,
        due_at=due_at,
        source="manual",
        created_by_id=user.id,
        assigned_role=None,
        assigned_to_id=user.id,
    )
    session.add(task)
    await session.commit()
    return {
        "task_id": str(task.id),
        "title": title,
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "due_at": due_at.isoformat() if due_at else None,
        "priority": priority,
        "deal_link": f"/deals/{entity_id}" if entity_type == "deal" else "",
    }


# ── confirm / cancel state machine ────────────────────────────────────────────


def find_action(artifacts: Optional[list], action_id: str) -> Optional[dict]:
    for artifact in artifacts or []:
        if isinstance(artifact, dict) and artifact.get("type") == PENDING_ACTION_TYPE and artifact.get("action_id") == action_id:
            return artifact
    return None


def can_claim(action: dict, now: datetime) -> bool:
    """A pending action, or one whose apply crashed long enough ago."""
    status = action.get("status")
    if status == STATUS_PENDING:
        return True
    if status == STATUS_APPLYING:
        try:
            claimed = datetime.fromisoformat(str(action.get("claimed_at")))
        except ValueError:
            return True
        return now - claimed > STALE_CLAIM
    return False


def with_action(artifacts: list, action_id: str, **updates: Any) -> list:
    """A NEW artifacts list with one action updated — JSONB columns only
    persist a reassigned value, never an in-place mutation."""
    out = []
    for artifact in artifacts or []:
        if isinstance(artifact, dict) and artifact.get("type") == PENDING_ACTION_TYPE and artifact.get("action_id") == action_id:
            artifact = {**artifact, **updates}
        out.append(artifact)
    return out


async def apply_action(session: AsyncSession, *, user, action: dict) -> dict:
    if action.get("kind") == KIND_DEAL_UPDATE:
        return await apply_deal_update(session, user=user, action=action)
    if action.get("kind") == KIND_TASK_CREATE:
        return await apply_task_create(session, user=user, action=action)
    raise ActionError("Unknown action.")
