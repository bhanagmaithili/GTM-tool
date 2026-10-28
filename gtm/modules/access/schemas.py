"""Permissions as Settings shows them, and the access log."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class PermissionInfo(BaseModel):
    key: str
    label: str
    does: str
    group: str


class PersonAccess(BaseModel):
    user: PersonRef
    role: str
    personal: dict[str, bool] = Field(description="Permissions given (true) or taken away (false) on top of the role.")
    effective: list[str] = Field(description="Everything this person may do now.")


class AccessView(BaseModel):
    permissions: list[PermissionInfo]
    roles: dict[str, list[str]] = Field(description="What each non-admin role may do. Admins may do everything.")
    people: list[PersonAccess]
    can_edit: bool = Field(description="Only admins change permissions.")


class RolesUpdate(BaseModel):
    roles: dict[str, dict[str, bool]] = Field(description="role → permission → on/off; roles and permissions left out keep theirs.")


class PersonalUpdate(BaseModel):
    capability: str
    allowed: bool | None = Field(description="true gives it, false takes it away, null goes back to the role's setting.")


class AccessEvent(BaseModel):
    id: uuid.UUID
    occurred_at: UtcDatetime
    action: str
    action_label: str
    actor: PersonRef | None
    impersonated_by: PersonRef | None
    summary: str
    target_type: str | None
    target_id: str | None
    detail: dict[str, Any]


class AccessLog(BaseModel):
    items: list[AccessEvent]
    actions: dict[str, str]


class ExportNote(BaseModel):
    what: str = Field(max_length=200, description="The file, e.g. pipeline-deals-visible-2026-10-27.csv.")
    rows: int = Field(ge=0, le=1_000_000)
