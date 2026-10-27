from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.picklists import Color, PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class FlagGroupRead(BaseModel):
    title: str
    flags: dict[str, str] = Field(description="Flag -> what it does, in plain words.")
    help: str
    single: bool = Field(description="At most one of these flags per option.")
    none: str = Field(description="The label for none of them, when single.")
    one_option: bool = Field(description="Only one option in the list may carry the flag.")


class FieldRead(BaseModel):
    entity: str
    field: str
    title: str
    description: str
    fixed: bool = Field(description="Options can be renamed, recoloured, reordered and re-flagged, but not added or removed.")
    template: str | None = Field(description="What the hint holds when it's long text (an email, a prompt, a playbook).")
    values_from_label: bool
    section: str = Field(description="Where Settings edits it: 'fields', or e.g. 'pipeline'.")
    groups: list[FlagGroupRead]
    options: list[PicklistOption]
    defaults: list[PicklistOption]
    customized: bool
    updated_at: UtcDatetime | None
    updated_by: PersonRef | None


class FieldUpdate(BaseModel):
    options: list[PicklistOption] = Field(description="The whole list in order. A new option may leave its value blank; it's made from the label.")


class StageWrite(BaseModel):
    id: str | None = Field(default=None, description="Blank for a new stage: its id is made from the name. Existing ids never change.")
    label: str
    group: Literal["active", "closed"] = Field(description="Open stages are the live pipeline; closed ones end a deal.")
    color: Color
    funnel: Literal["tofu", "mofu", "bofu"] | None = Field(default=None, description="The funnel step the pipeline summary counts it under.")
    stall_days: int | None = Field(default=None, ge=1, le=365, description="Business days before a deal here counts as stalled; blank never flags it. Open stages only.")
    probability: float = Field(default=0, ge=0, le=1, description="The chance a deal here closes won: weights the forecast.")
    rules: dict[str, bool] = Field(default_factory=dict, description="Stage-rule flags: what a deal needs at this stage.")


class StageRead(StageWrite):
    id: str
    deals: int = Field(description="Live deals in this stage.")
    trashed: int = Field(description="Deals in Trash still in this stage; they block removing it too.")
    built_in: bool = Field(description="The app keeps this stage (Backlog): it can't be removed.")


class PipelineRead(BaseModel):
    stages: list[StageRead]
    rule_groups: list[FlagGroupRead] = Field(description="The stage rules an admin can switch, grouped as on a stage.")


class PipelineWrite(BaseModel):
    stages: list[StageWrite] = Field(description="Every stage in board order. Leaving one out removes it, refused while deals are in it.")
