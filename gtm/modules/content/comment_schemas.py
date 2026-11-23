"""Comment fields for the piece page (P1): a comment may quote the text it is about, and a resolved comment says so. Additive: a plain comment is exactly as before."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    quote: str | None = Field(None, max_length=2000, description="The words of the draft this comment is about, when it was made on a selection.")
    prefix: str | None = Field(None, max_length=200, description="A few words before the quote, to find it again if the same words appear twice.")
    suffix: str | None = Field(None, max_length=200, description="A few words after the quote.")


class CommentFields(BaseModel):
    """Mixed into the history line: filled for comment lines (and 'comment_resolved' lines name the comment they close)."""

    quote: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    resolved: bool | None = Field(None, description="Comment lines only: true once someone resolved it (or it was the note kept with an approval).")
    comment_id: uuid.UUID | None = Field(None, description="'comment_resolved' lines only: the comment this line closed.")


class DetailComments(BaseModel):
    """Mixed into the piece read."""

    open_comments: int = Field(0, description="People's comments on this piece not yet resolved. On the approve answer: how many were still open when it was approved.")
    waiting_on_author: bool = Field(False, description="In review, but a reviewer's comment is waiting for the author's answer: it is on the author's To review tab (the reviewer's Pending approval) until the author resolves every such comment or sends it for review again. The status stays in_review.")


class WaitingOn(BaseModel):
    """Mixed into every piece read and list row (content/waiting_on.py is the one source)."""

    waiting_on: PersonRef | None = Field(None, description="Who the piece is waiting on now: the author (draft, sent back, or a reviewer's comment to answer), the current reviewer, whoever makes an approved piece live; nobody once posted. The ONE field the piece page and the Pieces list both show.")
