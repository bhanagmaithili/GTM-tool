"""The Brief check: did the draft meet the brief the slot was written from? Plain checks of the piece against its slot brief and the channel's limits, shown beside the Checker's verdict in Review and send. WARN ONLY: nothing blocks, nothing is sent,
no model and no paid call. It checks presence and counts, never quality.

THE KEYWORD INCLUSION GUIDE (one fixed rule set, shown to the author with the result). The PRIMARY keyword is the first of the brief's keyword set (the Research agent's high-priority one, else the first; for hand-typed keywords, the first typed). A long text (300 words or
more) needs it in: the title, the first 100 words, at least one subheading, and the last paragraph. A short text (a post) needs it once anywhere. Every other (SECONDARY) keyword must appear at least once. Matching ignores case and punctuation.
OTHER CHECKS  Length (the channel's own Maximum length, else the Limits block's range for the piece type) and the call to action (the brief's CTA wording is in the text, or the piece has a call to action of its own).
"""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import draft_text, piece_extras, piece_fields
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import research
from gtm.modules.marketing_plan import limits

LONG_WORDS = 300
LEAD_WORDS = 100
PASS, WARN, NA = "pass", "warn", "na"
GUIDE = [
    "The first keyword in the brief's set is the primary keyword; the rest are secondary.",
    f"A text of {LONG_WORDS} words or more needs the primary keyword in its title, in its first {LEAD_WORDS} words, in at least one subheading and in its last paragraph.",
    "A shorter text (a post) needs the primary keyword once anywhere.",
    "Every secondary keyword appears at least once.",
]
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$|<h[1-6][^>]*>(.*?)</h[1-6]>", re.MULTILINE | re.IGNORECASE)
TYPE_OF_KIND = {"ai_answer": "ai_answers", "community_answer": "community_answer"}


class BriefCheckRow(BaseModel):
    key: str
    label: str
    status: str = Field(description="pass, warn or na (nothing in the brief to check).")
    detail: str


class BriefCheck(BaseModel):
    has_brief: bool = Field(description="False when no slot brief is found for this piece (a piece made by hand, outside Plan): nothing is checked against it.")
    summary: str
    rows: list[BriefCheckRow]
    guide: list[str] = Field(default_factory=lambda: list(GUIDE))


def _norm(text: str | None) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def has(text: str | None, keyword: str) -> bool:
    """The keyword's words, in order, in the text (case, spacing and punctuation ignored)."""
    needle = _norm(keyword)
    return bool(needle) and f" {needle} " in f" {_norm(text)} "


def _keywords(brief: dict[str, Any], approved_set: list[dict[str, Any]]) -> list[str]:
    if brief.get("keyword_source") == "hand":
        return [str(k).strip() for k in brief.get("hand_keywords") or [] if str(k).strip()]
    ranked = sorted((k for k in approved_set if isinstance(k, dict) and str(k.get("keyword") or "").strip()), key=lambda k: 0 if str(k.get("priority") or "").lower() == "high" else 1)  # stable: the set's own order within a priority
    return [str(k["keyword"]).strip() for k in ranked]


def evaluate(piece: Piece, brief: dict[str, Any] | None, approved_set: list[dict[str, Any]], length_range: tuple[int, int]) -> BriefCheck:
    """The checks for one piece against one brief, pure: the caller reads the brief, the approved keyword set and the length range."""
    text = draft_text.view(piece.body or "", None, None, None, None, piece.kind).text.strip()
    words = text.split()
    rows: list[BriefCheckRow] = []
    low, high = length_range
    size = len(text)
    if low or high:
        ok = size >= low and (not high or size <= high)
        rows.append(BriefCheckRow(key="length", label="Length", status=PASS if ok else WARN, detail=f"{size:,} characters; the allowed range is {low:,} to {high:,}." if ok else f"{size:,} characters is {'below' if size < low else 'above'} the allowed {low:,} to {high:,}."))
    keywords = _keywords(brief or {}, approved_set)
    if not keywords:
        rows.append(BriefCheckRow(key="keywords", label="Keywords", status=NA, detail="The brief has no keywords to check."))
    else:
        primary, secondary = keywords[0], keywords[1:]
        if len(words) >= LONG_WORDS:
            headings = [next(g for g in m.groups() if g) for m in _HEADING.finditer(piece.body or "") if any(m.groups())]
            paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
            parts = (("the title", has(piece.title, primary)), (f"the first {LEAD_WORDS} words", has(" ".join(words[:LEAD_WORDS]), primary)),
                     ("a subheading", any(has(h, primary) for h in headings)), ("the last paragraph", bool(paragraphs) and has(paragraphs[-1], primary)))  # fmt: skip
            missed = [where for where, ok in parts if not ok]
            rows.append(BriefCheckRow(key="primary", label="Primary keyword", status=WARN if missed else PASS,
                                      detail=f"“{primary}” is missing from {', '.join(missed)}." if missed else f"“{primary}” is in the title, the first {LEAD_WORDS} words, a subheading and the last paragraph."))
        else:
            ok = has(text, primary) or has(piece.title, primary)
            rows.append(BriefCheckRow(key="primary", label="Primary keyword", status=PASS if ok else WARN, detail=f"“{primary}” {'appears' if ok else 'does not appear'} in the text."))
        if secondary:
            gone = [k for k in secondary if not (has(text, k) or has(piece.title, k))]
            rows.append(BriefCheckRow(key="secondary", label="Secondary keywords", status=WARN if gone else PASS, detail=f"Missing: {', '.join(gone)}." if gone else f"All {len(secondary)} appear."))
    cta = str((brief or {}).get("cta") or (brief or {}).get("call_to_action") or "").strip()
    if not cta:
        rows.append(BriefCheckRow(key="cta", label="Call to action", status=NA, detail="The brief names no call to action."))
    else:
        ok = has(text, cta) or bool((piece.cta_text or "").strip())
        rows.append(BriefCheckRow(key="cta", label="Call to action", status=PASS if ok else WARN, detail=f"“{cta}” is in the draft or set on the piece." if ok else f"“{cta}” is not in the draft, and the piece has no call to action of its own."))
    checked = [r for r in rows if r.status != NA]
    met = sum(1 for r in checked if r.status == PASS)
    return BriefCheck(has_brief=brief is not None, summary=(f"{met} of {len(checked)} checks met the brief." if checked else "Nothing in the brief to check."), rows=rows)


async def check(session: AsyncSession, piece: Piece) -> BriefCheck:
    """The brief check for a piece: its slot's brief (none for a piece made outside Plan), the slot's keyword set, and the length range of its channel and type."""
    run = await piece_extras.run_of(session, piece.id)
    brief = dict(run.brief) if run is not None and isinstance(run.brief, dict) else None
    rset = await research.get_set(session, run.id) if run is not None else None
    record = piece_fields.record_of(await piece_fields.records(session), piece.channel)
    type_key = TYPE_OF_KIND.get(piece.kind, "piece")
    found = next((row for row in await limits.read(session) if row.type_key == type_key), None)
    low, high = (found.min, found.max) if found is not None else (0, 0)
    own = piece_fields.max_length(record) if record is not None else 0
    if brief is None:
        out = evaluate(piece, None, [], (low, own or high))
        out.rows = [r for r in out.rows if r.key == "length"]
        out.summary = "This piece was not made from a Plan slot, so only its length is checked." if out.rows else "This piece was not made from a Plan slot, so there is no brief to check it against."
        return out
    return evaluate(piece, brief, list(rset.keywords) if rset is not None else [], (low, own or high))
