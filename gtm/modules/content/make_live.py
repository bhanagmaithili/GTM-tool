"""Make live without a public address: a newsletter sent from Brevo, or a piece posted with an explicit 'no link'. The link path stays posting.apply_posted.

What starts the 14-day measure: the Measure task (content_sequences/measure_tasks.py) counts from the piece's ``posted_at``, and the card's numbers need the piece's marketing asset (written only
by a real address). So here: Brevo sets ``posted_at`` to the send date (the task is due from that date; there is no Brevo stats source in the measure yet, so no numbers) and 'no link' leaves ``posted_at`` empty,
so no measure starts at all. Nothing is posted or sent from here.
"""
from __future__ import annotations

from datetime import datetime, time

from gtm.modules.content import service
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import MarkPosted
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

BREVO_PREFIX, NO_LINK_TEXT = "Sent from Brevo on ", "Posted with no link"
NO_MEASURE = "Measure not started: no link"


def how_posted(piece: Piece, body: str | None) -> str | None:
    """link / brevo / no_link from the posted event's body; None when the piece is not posted."""
    if piece.status != "posted":
        return None
    if (body or "").startswith(BREVO_PREFIX):
        return "brevo"
    return "no_link" if body == NO_LINK_TEXT else "link"


def apply_without_link(session, actor: Actor, piece: Piece, body: MarkPosted) -> None:
    """Posted with no address. Does not commit."""
    now = utc_now_naive()
    if body.how == "brevo":
        if piece.kind != "newsletter":
            raise Unprocessable("Sent from Brevo is for a newsletter. Give the address it was posted at instead.")
        day = body.sent_on or now.date()
        if day > now.date():
            raise Unprocessable("The send date can't be in the future.")
        piece.posted_at, text = datetime.combine(day, time(9, 0)), f"{BREVO_PREFIX}{day.isoformat()}"
    elif body.how == "no_link":
        piece.posted_at, text = None, NO_LINK_TEXT
    else:
        raise Unprocessable("Give the address it was posted at, or say it was sent from Brevo, or choose No link.")
    piece.status, piece.posted_url, piece.owner_id = "posted", None, None
    session.add(service.Event(piece_id=piece.id, kind="posted", by_id=actor.user_id, body=text, created_at=now))
    piece.updated_at = now
