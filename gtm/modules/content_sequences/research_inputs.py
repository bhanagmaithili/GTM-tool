"""What the content pipeline's drafter reads as research. Studio's article and comparison drafters REFUSE to draft (status error, no draft) when ``research`` (article) or ``competitor_research`` (comparison page) is empty,
so the CRM builds both from what it already has and, when there is nothing to build them from, the run waits with a plain reason instead of failing at Studio.

- ``research`` (a list of {title, url, summary, source}, the shape of Studio's own default ``[]``): the call's source-library summaries (approved facts: title, summary, url), the evidence and notes of the backlog idea this run took as its theme, the theme brief
  (why now, audience, angle), and the author's pasted Research notes (an article's, and a comparison page's too, since its drafter reads ``research`` as well).
- ``competitor_research`` (the same shape): the author's pasted Research notes on a comparison page, one item per pasted block.

Only a comparison page waits: until the rival is named and research about them is pasted. An article and a page run exactly as they did before, with ``research`` carrying whatever items there are (an empty list when none). Read only; nothing is sent or written here.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import competitor, research_notes
from gtm.modules.content_plan import tsia
from gtm.modules.content_plan import research as research_sets
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action, refresh_inputs, seo_evidence, slot_competitor
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Idea

MAX_ITEMS = 12  # per source of research
MAX_TOTAL = 24
NEEDS = ("comparison_page",)  # the kind that waits: its drafter refuses without research about the rival (an article and a page have drafted without any)
_URL = re.compile(r"https?://[^\s<>\")\]]+", re.IGNORECASE)


def _item(title: str, summary: str, *, url: str | None = None, source: str) -> dict[str, Any]:
    return {"title": " ".join(title.split())[:200], "url": url, "summary": summary.strip()[:1500], "source": source}


def notes_items(text: str | None, *, source: str) -> list[dict[str, Any]]:
    """One item per pasted block (blocks are separated by a blank line); a block's first web address is its url and its first line its title."""
    out = []
    for block in (b.strip() for b in (text or "").replace("\r\n", "\n").split("\n\n")):
        if not block:
            continue
        found = _URL.search(block)
        first = block.splitlines()[0].strip()
        out.append(_item(first or "Research note", block, url=found.group(0).rstrip(".,;") if found else None, source=source))
    return out[:MAX_ITEMS]


async def idea_of(session: AsyncSession, run: Any) -> Idea | None:
    """The backlog idea this run took as its theme (the idea records the run that used it)."""
    return await session.scalar(select(Idea).where(Idea.run_id == run.id).order_by(Idea.updated_at.desc()).limit(1)) if run is not None else None


def idea_items(idea: Idea | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the idea's evidence, one item each; the theme brief: why now, who it is for, the angle, the phrase to win)."""
    if idea is None:
        return [], []
    evidence = []
    for e in idea.evidence or []:
        e = e if isinstance(e, dict) else {"excerpt": str(e)}
        said = str(e.get("excerpt") or "").strip()
        ref = str(e.get("ref") or "").strip()
        if said or ref:
            evidence.append(_item(str(e.get("source") or ref or "Evidence"), said or ref, url=ref if ref.lower().startswith(("http://", "https://")) else None, source="backlog idea evidence"))
    brief = [f"{label}: {value}" for label, value in (("Why now", idea.why_now), ("Audience", idea.audience), ("Angle", idea.angle), ("Phrase to win", idea.target_phrase)) if (value or "").strip()]
    return evidence[:MAX_ITEMS], ([_item(f"Theme brief: {idea.title}", "\n".join(brief), source="backlog idea")] if brief else [])


def library_items(library: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The source library's entries that say something, as research items (title, summary, url)."""
    return [_item(str(s.get("title") or s.get("source_id") or "Source"), str(s.get("summary") or ""), url=s.get("url") or None, source="source library") for s in (library or []) if str(s.get("summary") or "").strip()][:MAX_ITEMS]


def _run_notes(run: Any) -> list[dict[str, Any]]:
    """The period's Notes (one item per blank-line block, each with its first web address) and its References (the same), for every kind."""
    return [*notes_items(getattr(run, "notes", None), source="idea notes"), *notes_items(getattr(run, "references", None), source="period references")]


async def for_run(session: AsyncSession, run: Any, piece: Piece | None, kind: str, library: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """{research, competitor_research} for the pipeline call, both lists (empty when there is nothing). ``library`` is the call's own source_library."""
    idea = await idea_of(session, run)
    evidence, brief = idea_items(idea)
    seo = [] if piece is not None and piece.id in await research_notes.evidence_off(session, [piece]) else await seo_evidence.items(session, piece, idea)  # what Search Console, the website checks and the AI answers audit say; the author can turn it off per piece
    notes = await slot_competitor.notes(session, run, piece)
    pasted = notes_items(notes, source="author's research notes")
    sources = library_items(library)
    said = [*_run_notes(run), *await research_sets.run_items(session, run), *tsia.items(run)]  # the TSIA findings the author kept, each with its TSIA link  # Content > Plan: the slot's approved keyword set, read through, no second copy
    if kind == "comparison_page":
        out: dict[str, Any] = {"research": [*said, *evidence, *brief, *seo, *sources, *pasted][:MAX_TOTAL], "competitor_research": pasted}
        own = (await competitor.values(session, [piece])).get(piece.id) if piece is not None else None
        if not own and (rival := slot_competitor.of_brief(run)[0]):
            out["competitor"] = rival  # the piece names none (or there is no piece yet): the slot brief's rival reaches the payload; a piece that names one already set it
        return out
    if kind == "article":
        return {"research": [*said, *evidence, *brief, *seo, *pasted, *sources][:MAX_TOTAL], "competitor_research": []}
    return {"research": [*said, *evidence, *brief, *seo, *sources][:MAX_TOTAL], "competitor_research": []}  # a page: no Research notes box, so what its sources, idea and the run's notes say


async def gap_message(session: AsyncSession, run: Any, piece: Piece | None, kind: str) -> str | None:
    """Why the pipeline can't be asked yet, in plain words; None when it can. Only a comparison page can wait: it needs the rival named and the author's pasted research about them (its drafter refuses without them); an article and a page never wait."""
    if said := await refresh_inputs.gap(session, run, await idea_of(session, run), kind):  # a (refresh) theme with no address for the page it replaces: the Brief would ask for it and end the run
        return said
    if kind not in NEEDS:
        return None
    notes = await slot_competitor.notes(session, run, piece)  # the piece's own, else what the slot's brief carries (a comparison slot has no piece yet)
    named = await slot_competitor.rival(session, run, piece)
    missing = [words for words, found in (("name the competitor", named), ("paste public, recent research about them under Research notes (links and key facts, one block per source)", notes)) if not found]
    if not missing:
        return None
    return f"{next_action.RESEARCH_WAIT}. A comparison page needs the rival and real research about them: {' and '.join(missing)}. Do it on this period's piece in Review and send, then press Draft now (or the daily check starts it)."
