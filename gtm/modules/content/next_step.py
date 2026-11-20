"""The second line of a Review & send row: the next step, in words, for the person looking. Display only; the buttons keep the rules."""
from __future__ import annotations

import uuid

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import AcceptedFail
from gtm.modules.content_sequences.next_action import Resolved


def _step(piece: Piece) -> str:
    chain = piece.chain or []
    return chain[piece.chain_step]["label"] if chain and piece.chain_step < len(chain) else "approval"


def text(piece: Piece, viewer_id: uuid.UUID, names: dict[uuid.UUID, str], publisher_id: uuid.UUID | None, accepted: AcceptedFail | None, resolved: Resolved | None = None) -> str | None:
    """names maps user ids to names (author, owner, approver, approver of the approval, publisher). ``resolved`` is the Sequences page's own next step for the run that made the piece
    (content_sequences/piece_next.py): an empty draft whose run still waits for its theme says "choose the theme", whatever the piece's status."""
    who = lambda i: "you" if i == viewer_id else names.get(i, "someone") if i else "someone"  # noqa: E731
    if piece.status in ("draft", "sent_back"):
        if not (piece.body or "").strip():
            if resolved is not None and resolved.kind == "theme_request":
                return "next step: choose the theme" if resolved.who in (None, viewer_id) else f"next step: {who(resolved.who)} chooses the theme"
            return "next step: the agent drafts it" if resolved is not None and resolved.kind == "agent" and resolved.state == "on_track" else "next step: write the draft"
        if piece.status == "sent_back":
            return f"next step: {who(piece.author_id)} change{'' if piece.author_id == viewer_id else 's'} it and send it for review"
        return "next step: send it for review" if piece.approver_id else "next step: pick who approves it"
    if piece.status == "in_review":
        if piece.approver_id == viewer_id:
            return f"waiting on you: {_step(piece)}"
        return f"waiting on {who(piece.approver_id)}: {_step(piece)}"
    if piece.status == "approved":
        done = f"approved by {names.get(piece.approved_by_id, 'someone') if piece.approved_by_id else 'someone'}"
        if accepted:
            done += f", accepted with {accepted.count} Checker fail{'s' if accepted.count != 1 else ''}"
        return f"{done} · next step: {who(publisher_id)} {'make' if publisher_id == viewer_id else 'makes'} it live"
    return "posted" if piece.status == "posted" else None
