"""What the approval request page reads and sends: one request with its linked documents and ONE history (answers, comments, notes, changes, emails)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from gtm.modules.events.finance_schemas import FinanceEventSummary
from gtm.modules.events.schemas import DecisionView, DocumentView
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class HistoryItem(BaseModel):
    """One line of the history. ``decision`` is the word when ``kind`` is "decision" (approve, reject, go, ...)."""

    id: uuid.UUID
    kind: Literal["ask", "note", "comment", "document", "change", "decision", "email", "email_reply"]
    text: str | None = None
    hint: str | None = None  # an emailed reply that reads like a decision: it is only a note
    decision: str | None = None
    by: PersonRef | None = None
    at: UtcDatetime


class ApprovalRequest(BaseModel):
    id: uuid.UUID
    event: FinanceEventSummary
    kind: str
    status: str
    mode: str = "sequence"
    purpose: str | None = None
    note: str | None = None
    amount_cents: int | None = None
    currency: str
    # Who is paid. Empty on the request means the event's organiser, and ``vendor_is_default`` says so.
    vendor: str | None = None
    vendor_is_default: bool = False
    requested_by: PersonRef | None = None
    created_at: UtcDatetime
    decided_at: UtcDatetime | None = None
    outcome: str | None = None
    still_needed: list[PersonRef] = []
    decisions: list[DecisionView] = []
    can_decide: bool = False
    # Documents linked to this request, and the event's other documents that could be linked.
    linked_documents: list[DocumentView] = []
    available_documents: list[DocumentView] = []
    history: list[HistoryItem] = []
    can_note: bool = False
    can_link: bool = False
    can_edit: bool = False


class ApprovalNote(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ApprovalDocumentLink(BaseModel):
    """Either an existing document of the event (``document_id``), or a new Drive link (filename, url, kind) that is added to the event and linked."""

    document_id: uuid.UUID | None = None
    filename: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    kind: Literal["quote", "agreement", "insurance", "manual", "floorplan"] | None = None

    @model_validator(mode="after")
    def _one_way(self) -> "ApprovalDocumentLink":
        if (self.document_id is not None) == all((self.filename, self.url, self.kind)):
            raise ValueError("Pick a document of the event, or give the file's name, Drive link and kind.")
        return self


class ApprovalEdit(BaseModel):
    amount_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    vendor: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class EmailTestResult(BaseModel):
    queued: int
    sent_to: str
    detail: str


class EmailReplyTest(BaseModel):
    """A pasted sample reply for the admin's check. ``text`` may include the quoted approval email (its [Approval #...] reference); ``subject`` may carry it instead."""

    text: str = Field(max_length=20000)
    from_email: str = Field(max_length=320)
    subject: str = Field(default="", max_length=500)


class EmailReplyTestResult(BaseModel):
    """What would be captured, and why or why not. Nothing was read from a mailbox and nothing was written."""

    outcome: str  # captured | no_token | no_request | not_allowed | empty
    detail: str
    approval_id: uuid.UUID | None = None
    from_name: str | None = None
    cleaned_text: str = ""
    hint: str | None = None
    switch_on: bool  # whether the tick would capture a real reply right now (both switches on)
    history_line: str | None = None
