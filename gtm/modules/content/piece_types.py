"""The channel setup's "Piece type" (Content template), said once: which format word it hands the Studio agent and which editor it opens. Pure data, no imports, so the agent payload and the piece read can both use it.

Piece type -> Studio's format word (the one the pipeline branches on: article | page | comparison; any other word goes to Studio's general drafter, as an unlisted format does today): article -> article; page -> page; social_post -> social;
email_issue -> email; video_script -> script; short_answer -> community; account_page -> page. A channel with no Piece type set keeps the piece kind it always used. The editor: a social post, a short answer and a video script
open the plain editor unless the channel's own Editor setting says otherwise; everything else opens rich text. The piece's own editor choice and the channel's Editor setting both still win (content.piece_fields.rich_editor).
"""
from __future__ import annotations

FORMAT = {"article": "article", "page": "page", "social_post": "social", "email_issue": "email", "video_script": "script", "short_answer": "community", "account_page": "page"}
PLAIN = frozenset({"social_post", "short_answer", "video_script"})


def format_of(piece_type: object) -> str | None:
    """Studio's format word for a Piece type, or None when none is set (or it is not one of the choices)."""
    return FORMAT.get(str(piece_type or ""))


def default_editor(piece_type: object) -> str:
    return "plain" if str(piece_type or "") in PLAIN else "rich"
