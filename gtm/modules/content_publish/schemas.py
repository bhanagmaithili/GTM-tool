from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Destination = Literal["framer", "linkedin", "brevo", "youtube", "chat", "other"]


class ProfileChoice(BaseModel):
    key: str = Field(description="'company' or a person's user id.")
    label: str
    url: str | None = Field(description="The LinkedIn address it opens, when one is saved.")


class PublishRow(BaseModel):
    piece_id: uuid.UUID
    title: str
    is_test: bool = Field(False, description="A TEST-titled piece: shown, with a Test tag.")
    channel: str | None
    destination: Destination
    state: Literal["ready", "staged", "posted"]
    publish_date: datetime | None = Field(description="Shown, not edited: when it was approved (the channel schedule sets the date once track D lands).")
    text: str = Field(description="The approved text Copy text copies.")
    profile: str | None = Field(None, description="LinkedIn only: the profile the author chose.")
    profiles: list[ProfileChoice] = Field(default_factory=list)
    post_address: str | None = None
    posted_at: datetime | None = None
    posted_by: str | None = None
    can_mark_posted: bool = Field(description="A person may mark it posted now (LinkedIn by hand only).")
    note: str = Field(description="What happens next, in plain words.")


class PublishList(BaseModel):
    rows: list[PublishRow]


class NewFlowSettings(BaseModel):
    people: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class PublishProfileIn(BaseModel):
    profile: str = Field(max_length=64, description="'company' or a user id with a saved profile.")


class MarkPostedIn(BaseModel):
    url: str = Field(max_length=2000, description="The address where it was posted. Required for hand-posting; a test address is allowed.")


class LinkedinPosted(BaseModel):
    url: str = Field(max_length=2000, description="The post address on LinkedIn. Required.")


class FlowStep(BaseModel):
    label: str
    kind: str = Field(description="theme_request, agent, review, approve or publish.")
    person: str | None = Field(None, description="Who does the step, by name.")


class PieceDoor(BaseModel):
    is_test: bool = Field(False, description="The title contains the word TEST: the piece page shows a Test tag.")
    open: bool = Field(description="True when this piece's channel is on the new flow and you may use the piece page. The page opens only then; otherwise the piece stays in Review and send.")
    steps: list[FlowStep] = Field(default_factory=list, description="The steps of the run that made this piece (its own copy, taken when the run was made, so it never changes after Send for review). Empty for a piece with no run.")
    needs_attention: str | None = Field(None, description="When the agent's answer for this piece failed its contract (the run's state is Needs attention): Studio's reason in plain words. Nothing was retried or spent; a person writes the draft or presses Draft now.")


class PieceListRow(BaseModel):
    piece_id: uuid.UUID
    title: str
    is_test: bool = Field(False, description="A TEST-titled piece: shown, with a Test tag.")
    kind: str
    channel: str | None
    status: Literal["draft", "in_review", "sent_back", "approved", "posted"]
    waiting_on: str | None = Field(description="Who it is waiting on now.")
    waiting_on_id: uuid.UUID | None
    author: str | None
    updated_at: datetime


class PieceList(BaseModel):
    rows: list[PieceListRow]
    channels: list[str] = Field(description="The channels on the new flow that have pieces, for the Channel filter.")


class AccountRef(BaseModel):
    id: uuid.UUID
    name: str
    owner: str | None = Field(None, description="The account's owner: who a piece about it goes to for approval.")
