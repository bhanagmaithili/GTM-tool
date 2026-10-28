"""Alert rules as Settings shows them, and an alert as the delivery job sends it."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class AlertSettingField(BaseModel):
    key: str
    label: str
    kind: Literal["number", "people", "weekday"]
    hint: str | None
    unit: str | None
    min: int | None
    max: int | None


class AlertRule(BaseModel):
    key: str
    label: str
    description: str
    who: str
    enabled: bool
    settings: dict[str, Any] = Field(description="Every field's value, defaults filled in.")
    fields: list[AlertSettingField]
    updated_by: PersonRef | None
    updated_at: UtcDatetime | None


class AlertRules(BaseModel):
    rules: list[AlertRule]
    people: list[PersonRef] = Field(description="Active teammates, for the people fields.")
    can_edit: bool


class AlertRuleUpdate(BaseModel):
    enabled: bool
    settings: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class AlertTask:
    """A task to create with the alert, e.g. a deal review."""

    entity_type: str
    entity_id: uuid.UUID
    title: str
    description: str
    due_in_days: int = 2


@dataclass(frozen=True)
class Alert:
    """One alert for one person; ``dedup_key`` keeps a rule from saying the same thing twice."""

    user_id: uuid.UUID
    kind: str
    title: str
    body: str
    dedup_key: str
    payload: dict[str, Any] = field(default_factory=dict)
    task: AlertTask | None = None
