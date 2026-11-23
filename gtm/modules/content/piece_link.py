"""The ONE place that says where a piece opens (P1 contract, 23 Nov 2026): /marketing/pieces?tab=<review|pending|ready|published>&piece=<id>, the tab being the one the piece is in FOR THE VIEWER. My day, the bell, emails and Sequences all ask here; the frontend redirect uses the same rule.

review = waiting on the viewer (their draft or sent-back piece, a piece in review whose step is theirs, or their own piece in review with a reviewer's comment to answer); pending = in review, waiting on someone else; ready = approved, not posted; published = posted. ``pieces_view.link_for`` works out "waiting on the viewer" from the single waiting-on logic.
"""
from __future__ import annotations

import uuid

PIECES = "/marketing/pieces"
# The status a bell kind stands for, for the person it is written to (a bell row names the piece, not its status, and the status may have moved on since). A comment bell goes to the author, who has the comment to answer.
BELL_STATUS = {"piece_to_review": "in_review", "piece_sent_back": "sent_back", "piece_approved_make_live": "approved", "piece_comment": "in_review"}


def tab_of(status: str | None, waiting_on_viewer: bool = True) -> str:
    if status == "approved":
        return "ready"
    if status == "posted":
        return "published"
    return "review" if waiting_on_viewer else "pending"


def piece_path(piece_id: uuid.UUID | str, status: str | None, waiting_on_viewer: bool = True) -> str:
    """The address for this piece in this status. ``waiting_on_viewer`` matters in review only (the reviewer's tab is review, everyone else's pending)."""
    return f"{PIECES}?tab={tab_of(status, waiting_on_viewer)}&piece={piece_id}"


def bell_path(kind: str, piece_id: uuid.UUID | str) -> str | None:
    """The address a Marketing piece bell opens; None for a kind that is not about a piece. Each of these bells is written to the person the piece waits on."""
    return piece_path(piece_id, BELL_STATUS[kind]) if kind in BELL_STATUS else None
