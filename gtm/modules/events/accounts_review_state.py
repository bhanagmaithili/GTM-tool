"""The review state of an event's account rows: who may decide, and the one place that changes a state and writes the history.

Imported rows start ``pending``; an approver adds them (``approved``) or ignores them with a reason (``ignored``) and can re-open an ignored one.
Every change appends a row to ``event_account_reviews``; the history is never edited, and a row's ``review_comment`` is its latest comment.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.accounts_models import EventAccountRecord, EventAccountReviewRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable

APPROVE = "approve_event_accounts"
PENDING, APPROVED, IGNORED = "pending", "approved", "ignored"
STATES = (PENDING, APPROVED, IGNORED)


def may_approve(actor: Actor) -> bool:
    """Only holders of the capability (given to a person in Settings) and admin-level roles. Marketing and the marketing head do not hold it."""
    return actor.can(APPROVE)


def require_approver(actor: Actor) -> None:
    if not may_approve(actor):
        raise Forbidden("Deciding which accounts join an event's list isn't part of your role.")


def require_comment(comment: str | None, what: str) -> str:
    text = (comment or "").strip()
    if not text:
        raise Unprocessable(f"Say why: a comment is needed to {what}.")
    return text[:2000]


def append(session: AsyncSession, row: Any, state: str, by: uuid.UUID | None, at: datetime, comment: str | None) -> None:
    """Change a row's state and keep the history line, in the caller's transaction."""
    row.review_state, row.review_comment, row.reviewed_by_id, row.reviewed_at, row.updated_at = state, comment, by, at, at
    session.add(EventAccountReviewRecord(id=uuid.uuid4(), row_id=row.id, event_id=row.event_id, workspace=row.workspace or workspace.current(session), state=state, comment=comment, by_id=by, at=at))


def start(session: AsyncSession, row: EventAccountRecord, *, approved: bool, by: uuid.UUID | None, at: datetime, comment: str | None = None) -> None:
    """A new row's first state: pending, or approved when an approver added it."""
    append(session, row, APPROVED if approved else PENDING, by, at, comment)
