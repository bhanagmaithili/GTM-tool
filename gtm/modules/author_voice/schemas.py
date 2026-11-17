from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class VoiceSample(BaseModel):
    title: str = Field("", max_length=200, description="What the sample is (a post, an article).")
    text: str = Field(max_length=3000, description="How they write: a real piece of their own writing.")
    url: str | None = Field(None, max_length=500, description="Where it was published, if it was.")


class AuthorVoice(BaseModel):
    user_id: uuid.UUID
    topics: list[str] = Field(description="What they speak on.")
    samples: list[VoiceSample] = Field(description="Samples of their own writing, newest first.")
    notes: str = Field(description="Anything the drafting agent should know about how they sound.")
    updated_at: datetime | None = Field(None, description="When it was last changed; empty when no voice is recorded yet.")


class AuthorVoiceChange(BaseModel):
    topics: list[str] = Field(default_factory=list, max_length=20)
    samples: list[VoiceSample] = Field(default_factory=list, max_length=5)
    notes: str = Field("", max_length=2000)


class BylineIssue(BaseModel):
    rule: str = Field(description="no_byline, byline_inactive, byline_not_in_chain, byline_step_mismatch, no_voice or voice_thin.")
    message: str = Field(description="In plain words, what is wrong and who can fix it.")
    blocking: bool = Field(description="True when the post cannot go for review until it is fixed; the rest are warnings.")


class BylineCheck(BaseModel):
    piece_id: uuid.UUID
    applies: bool = Field(description="Only founder and leader posts have a byline.")
    ok: bool
    issues: list[BylineIssue]
