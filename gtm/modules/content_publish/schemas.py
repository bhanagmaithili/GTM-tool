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


class PackageCaption(BaseModel):
    label: str
    text: str


class PackageRow(BaseModel):
    label: str
    value: str


class FramerView(BaseModel):
    """A Framer piece's state in Framer (new flow). The CRM only ever writes a DRAFT item; a person makes it live in Framer."""

    state: Literal["none", "draft", "live"]
    item_id: str | None = Field(None, description="The Framer item's id once the draft is written.")
    words: str | None = Field(None, description="'Draft in Framer, not live' while it is a draft there.")
    ready: bool = Field(description="The agent's package is there to put in Framer.")
    can_put: bool = Field(description="This person may press Put it in Framer as a draft now (author or admin, approved, package there).")
    again: bool = Field(description="A draft is already there: the button reads Update and writes the same item.")
    ask: str = Field(description="The words asked before the write.")


class FramerDraftIn(BaseModel):
    confirmed: bool = Field(False, description="The person said yes to: This writes a DRAFT item in Framer. Nothing goes live.")


class PackageView(BaseModel):
    """What the packager made for this piece, shown on the Publish step. Display only: nothing here posts or sends."""

    message_text: str | None = Field(None, description="The ready message (internal chat: at most 1,800 characters).")
    captions: list[PackageCaption] = Field(default_factory=list)
    link: str | None = Field(None, description="The tracked link in the message.")
    how_to_share: list[str] = Field(default_factory=list, description="Steps for the person who shares it, in order.")
    rows: list[PackageRow] = Field(default_factory=list, description="A Framer package: label and value rows (title, slug, expected address, author, FAQ and link counts).")


class BrevoDraft(BaseModel):
    """Newsletter pieces: the agent's Brevo package as it would become a draft campaign, and the draft if one was made. The CRM never sends, schedules or changes the status of a campaign."""

    subject: str | None = None
    preheader: str | None = None
    sender: str | None = Field(None, description="Name and address, as in the package.")
    list_ids: list[int] = Field(default_factory=list)
    link: str | None = Field(None, description="The tracked link in the package.")
    can_create: bool = Field(description="A Brevo package is ready and the piece is approved: the button shows.")
    reason: str | None = Field(None, description="When it cannot be made yet: what is missing, in plain words.")
    campaign_id: int | None = Field(None, description="Brevo's id for the draft the CRM made.")
    campaign_url: str | None = None
    made_at: datetime | None = None
    updated_at: datetime | None = None
    status_text: str | None = Field(None, description="'Draft in Brevo, not sent' once a draft exists.")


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
    framer: FramerView | None = Field(None, description="Framer pieces only: the draft in Framer and the Put it in Framer as a draft button.")
    brevo: BrevoDraft | None = Field(None, description="Newsletter (Brevo) pieces only: the package as a draft campaign and the draft's id, once made.")
    package: PackageView | None = Field(None, description="The packager's package for this piece (message text, captions, link, how to share) when the run that made it holds one; empty otherwise, and for a stub's note or a raw Studio answer.")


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
    package: PackageView | None = Field(None, description="What the packager made for this piece (its newest run's package), shown on the piece page as on the Publish screen. None while nothing a person can read was packaged. Display only.")
    agent_note: str | None = Field(None, description="What the run that made this piece says in plain words when it matters: waiting (with the reason), Drafting or Packaging now, a failed draft, or an approved piece that was not packaged. Needs attention has its own field above.")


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

