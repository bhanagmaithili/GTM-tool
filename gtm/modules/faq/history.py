"""Where a FAQ came from, as the reviewers see it: a kind and a date, such as "Email reply, 12 Nov" (Rakesh, 25 Nov 2026), never a company, a person's name or a link.

A suggestion carries it until it is decided. Accepting it into a FAQ, or merging it into one, writes one entry on that FAQ (``provenance``) so the source, when it was suggested,
when it was decided and by whom stay with the FAQ; ignoring it keeps its words on the Ignored tab, with the same facts, and it can be put back.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord

KINDS = {"email": "Email reply", "meeting": "Meeting", "single_call": "Meeting", "zippy": "Asked through Zippy"}


def kind_of(row: FaqSuggestionRecord) -> str:
    """The kind of source: found in an email reply or a meeting, asked through Zippy, or put in by a rep."""
    base = (row.added_via or "").removesuffix("_partner").removesuffix("_mixed")
    if base in KINDS:
        return KINDS[base]
    # No added_via: an email the daily step found (it points at the email), else a question a rep sent in.
    return KINDS["email"] if row.source_activity_id or row.source_at else "Asked by a rep"


def entry(row: FaqSuggestionRecord, how: str, by: uuid.UUID, now: datetime) -> dict[str, Any]:
    """What a FAQ keeps of a suggestion that was accepted into it ("accepted") or merged into it ("merged")."""
    return {"how": how, "kind": kind_of(row), "source_at": (row.source_at or row.created_at).isoformat(), "suggested_at": row.created_at.isoformat(), "decided_at": now.isoformat(), "by": str(by)}


def keep(faq: FaqRecord, row: FaqSuggestionRecord, how: str, by: uuid.UUID, now: datetime) -> None:
    faq.provenance = [*(faq.provenance or []), entry(row, how, by, now)]  # a new list: the column is only saved when it is replaced
