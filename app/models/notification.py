from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


# Notification `type` enum for the classic senders. Adding a new type requires:
#   (1) appending here,
#   (2) a label, box and priority in gtm/modules/inbox/kinds.py (the inbox and
#       the bell read every type from there; the alert rules' kinds live there too),
#   (3) adding an accept handler in app/api/v1/endpoints/notifications.py
#       (if the notification has an Accept action).
NOTIFICATION_TYPES = (
    # Reply-sentiment classifier detected a meeting was booked / the
    # prospect explicitly wants to meet. Accept = create a Deal in the
    # pipeline; payload carries the suggested fields.
    "meeting_booked_suggest_deal",
    # Informational: prospects and/or accounts were added (manual add or
    # import). Fanned out to admins + the assigned owner. No Accept action.
    "records_added",
    # Reminder nudges emitted by beat tasks. Both existed in production data
    # (376 rows) before they were registered here — keep this constant in sync
    # with every create_notification(type=...) call site, since the frontend
    # bell renders by type.
    "next_step_due",           # app/tasks/deal_reminders.py
    "prospect_followup_due",   # app/tasks/prospect_reminders.py
    # A Marketing Inbound account was assigned 24h ago and nobody has acted on it.
    "marketing_assignment_untouched",  # app/tasks/marketing_assignment_reminders.py
    # The same job once the lead pickup rule is on (Settings → Lead routing): the rep, then the approvers.
    "lead_pickup_overdue",
    # The deal cycle (gtm/modules/dealcycle/tell.py).
    "deal_brief_ready",
    "deal_cycle_reminder",
    "deal_notes_missing",
    "deal_pricing_approval",
    "deal_update_asked",
    "deal_update_answered",
    # An account left Partnerships for Sales (gtm/modules/sourcing/move_sides.py): Shahrukh and Anandraj hear it.
    "account_moved_side",
)


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", index=True)
    # Sales or Partnerships (spec 46.4). A new row takes its writer's choice, else the workspace it's made in (gtm.platform.workspace).
    workspace: Optional[str] = Field(default=None, sa_column=Column(String(16), nullable=False, server_default="sales"))
    type: str = Field(index=True)
    title: str
    body: Optional[str] = None
    action_payload: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    # Per-(user, dedup_key) uniqueness guards against webhook re-delivery
    # and re-classification spawning duplicate bell rows.
    dedup_key: Optional[str] = Field(default=None, index=True)
    read_at: Optional[datetime] = None
    dismissed_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class NotificationRead(SQLModel):
    id: UUID
    user_id: UUID
    type: str
    title: str
    body: Optional[str] = None
    action_payload: Optional[Any] = None
    dedup_key: Optional[str] = None
    read_at: Optional[datetime] = None
    dismissed_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
