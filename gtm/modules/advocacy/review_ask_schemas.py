"""Review asks: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.advocacy.schemas import AdvocacyCustomerRef as CustomerRef
from gtm.platform.schemas import PersonRef

Site = Literal["g2", "capterra", "gartner"]


class ReviewAskSettings(BaseModel):
    monthly_on: bool = Field(description="The monthly check that drafts a Review ask for each eligible customer. OFF until an admin turns it on.")
    send_on: bool = Field(description="Whether an approved Review ask may be sent from the account owner's Gmail. OFF until Rakesh approves: nothing leaves the CRM while it is off.")
    links: dict[str, str] = Field(description="The page on each review site where a customer leaves a review ('g2', 'capterra', 'gartner'). The tracked link adds the source to it.")
    slot_ready: bool = Field(description="Whether the Studio slot marketing.advocacy.review_ask is on and has its ID, so Studio can write the wording.")
    agent_on: bool = Field(default=False, description="Whether a draft also queues a Studio run to write the wording (tags only, never a customer name). OFF by default, and the slot must be on too.")
    standard_wording: str = Field(default="", description="The wording a draft starts from (with {name} and {link} where the customer's name and the tracked review link go): read-only, so an admin can see what a draft says before any is made.")
    won_rule_on: bool = Field(default=True, description="The eligible-client rule: only a customer with a Closed Won deal at least 'won_days' old may be asked. ON unless switched off.")
    won_days: int = Field(default=90, description="How many days old the Closed Won deal must be.")


class ReviewAskSettingsChange(BaseModel):
    won_rule_on: bool | None = None
    won_days: int | None = Field(None, ge=1, le=730)
    agent_on: bool | None = None
    monthly_on: bool | None = None
    send_on: bool | None = None
    links: dict[Site, str] | None = Field(None, description="Only the sites you send; an empty value clears one.")


class ReviewAskCandidate(BaseModel):
    account: CustomerRef
    owner: PersonRef = Field(description="The account owner, who approves the ask and sends it.")
    why: str = Field(description="Why this customer may be asked now, in plain words.")


class ReviewAskDraftIn(BaseModel):
    account_id: uuid.UUID
    site: Site = "g2"


class ReviewAskDraft(BaseModel):
    piece_id: uuid.UUID
    title: str
    link: str = Field(description="The tracked review link in the draft.")
    queued_in_studio: bool = Field(description="True when the Studio slot is on and the wording is being written there; false when the draft is the standard wording.")


class ReviewAskSendIn(BaseModel):
    to_email: str = Field(description="The customer contact's address.", max_length=320)
    contact_name: str | None = Field(None, max_length=200)
    subject: str = Field("A quick favour: a review of Beacon", max_length=300)


class ReviewAskSent(BaseModel):
    ask_id: uuid.UUID
    from_email: str
    next_ask_allowed_on: date | None


Issue = Literal["no_outcome", "agreed_not_done", "cooldown_broken", "approved_not_sent"]


class ReviewAskAuditRow(BaseModel):
    issue: Issue
    account: CustomerRef
    since: date | datetime | None
    days: int
    detail: str
    ask_id: uuid.UUID | None = None
    piece_id: uuid.UUID | None = None


class AskAudit(BaseModel):
    rows: list[ReviewAskAuditRow]
    counts: dict[str, int]
