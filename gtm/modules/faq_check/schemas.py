from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class CheckQuestion(BaseModel):
    faq_id: uuid.UUID
    question: str


class FaqCheckToday(BaseModel):
    """What the rep is asked now. ``due`` is false when they've answered in the last 24 hours, aren't a rep, or no FAQ is approved yet; the approved answers are never sent here."""

    due: bool
    check_id: uuid.UUID | None = None
    questions: list[CheckQuestion] = Field(default_factory=list)


class CheckAnswerIn(BaseModel):
    faq_id: uuid.UUID
    answer: str = Field(max_length=4000)


class FaqCheckAnswers(BaseModel):
    answers: list[CheckAnswerIn] = Field(max_length=10)


class CheckedAnswer(BaseModel):
    question: str
    your_answer: str
    correct_answer: str
    match_percent: int | None = Field(description="How much of the approved answer they got right, by meaning. None when it couldn't be marked: they still see the correct answer.")
    mistakes: list[str]
    missing: list[str]


class FaqCheckResult(BaseModel):
    percent: int | None = Field(description="The average of the answers that were marked; None when none could be.")
    items: list[CheckedAnswer]
