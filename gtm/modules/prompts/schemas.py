from __future__ import annotations

from pydantic import BaseModel, Field

from gtm.modules.prompts.vocabulary import MAX_INSTRUCTIONS, MAX_SAMPLES
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class PromptView(BaseModel):
    key: str
    label: str
    description: str
    instructions: str
    samples: list[str]
    default_instructions: str
    edited: bool = Field(description="Someone has changed it from how it started.")
    updated_by: PersonRef | None
    updated_at: UtcDatetime | None


class PromptsOverview(BaseModel):
    can_edit: bool
    max_samples: int
    prompts: list[PromptView]


class PromptChange(BaseModel):
    instructions: str = Field(min_length=1, max_length=MAX_INSTRUCTIONS)
    samples: list[str] = Field(default_factory=list, max_length=MAX_SAMPLES, description="Messages the team likes, for whoever's writing to learn from.")

