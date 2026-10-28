"""Record AE/SDR assignments of Marketing Inbound accounts.

A SQLAlchemy ``before_flush`` hook on the ORM Session: whenever a Company that
is a marketing account gets (or changes) its AE or SDR, one
MarketingAssignmentReminder row is queued for 24 hours later. Hooking the flush
instead of each endpoint means every assignment path is covered — single, bulk,
filter-wide, uploads, manual add — in the API and in the worker, and Account
Sourcing accounts (lead_origin != "marketing") are never recorded.

Single-prospect assignments don't start a clock: the endpoints that assign
prospects set ``session.info["skip_marketing_assignment_tracking"]`` because
they may backfill an empty account owner as a side effect.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.marketing_assignment_reminder import MarketingAssignmentReminder

REMINDER_DELAY = timedelta(hours=24)

_ROLE_ATTRS = (("ae", "assigned_to_id"), ("sdr", "sdr_id"))
# A shared account's marketing pair (regular accounts that also have marketing prospects).
_SHARED_ROLE_ATTRS = (("ae", "marketing_ae_id"), ("sdr", "marketing_sdr_id"))


def assignment_changes(company: Company, *, is_new: bool) -> list[tuple[str, object]]:
    """(role, user_id) pairs whose owner was just set or changed on a marketing account."""
    if company.lead_origin == "marketing":
        attrs = _ROLE_ATTRS
    elif company.marketing_shared_at is not None:
        attrs = _SHARED_ROLE_ATTRS
    else:
        return []
    state = inspect(company)
    out: list[tuple[str, object]] = []
    for role, attr in attrs:
        user_id = getattr(company, attr, None)
        if user_id is None:
            continue
        if is_new or state.attrs[attr].history.has_changes():
            out.append((role, user_id))
    return out


@event.listens_for(Session, "before_flush")
def _queue_marketing_assignment_reminders(session: Session, flush_context, instances) -> None:
    if session.info.get("skip_marketing_assignment_tracking"):
        return
    now = datetime.utcnow()
    queued: list[MarketingAssignmentReminder] = []
    for obj in list(session.new):
        if isinstance(obj, Company):
            for role, user_id in assignment_changes(obj, is_new=True):
                queued.append(_row(obj, role, user_id, now))
    for obj in list(session.dirty):
        if isinstance(obj, Company) and obj not in session.new:
            for role, user_id in assignment_changes(obj, is_new=False):
                queued.append(_row(obj, role, user_id, now))
    for row in queued:
        session.add(row)


def _row(company: Company, role: str, user_id, now: datetime) -> MarketingAssignmentReminder:
    return MarketingAssignmentReminder(
        company_id=company.id,
        user_id=user_id,
        role=role,
        assigned_at=now,
        remind_at=now + REMINDER_DELAY,
    )
