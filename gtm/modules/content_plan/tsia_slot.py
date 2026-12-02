"""The TSIA research agent's Studio slot (``marketing.research.tsia``, Studio agent "TSIA Scraper"): what the CRM sends it and how its answer is taken in. Kept free of heavy imports on purpose, because the Studio run dispatcher (sourcing.runs) imports it.

The agent reads public tsia.com pages only (the TSIA portal and paid research pages are blocked by TSIA's robots.txt, so it cannot open them) and answers with findings: a title, a tsia.com link, a short summary and, when the page states one, a statistic.
Studio is asked for JSON, but the answer is read tolerantly (a list under ``findings``, or text with tsia.com links in it), and nothing outside tsia.com is ever kept. A failed, empty or partial answer is said on the slot in plain words; nothing is lost and nothing is sent.
The findings are saved on the slot's brief (``brief["tsia"]``), outside the Plan fields, so saving the brief never wipes them. The author keeps or drops each one; only the kept ones reach the writer, with their TSIA links.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.sourcing.models import StudioRunRecord

SLOT = "marketing.research.tsia"
RUN_TYPE = "tsia_research"
KEY = "tsia"  # on run.brief: {state, topic, at, reason, items: [{title, url, summary, stat, kept}], ideas: [str]}
HOSTS = ("tsia.com",)
MAX_ITEMS = 10
MAX_IDEAS = 5
INSTRUCTION = (
    "Research the topic on tsia.com only (public pages; do not try the TSIA portal). Give up to 8 findings, each tied to one tsia.com page you actually read. "
    "A statistic is only a statistic when the page states it: otherwise leave stat empty, never invent or round one. Then give up to 3 content ideas for Beacon.li."
)
REPLY = {"findings": [{"title": "", "url": "https://www.tsia.com/...", "summary": "", "stat": ""}], "ideas": [""]}
_URL = re.compile(r"https?://[^\s<>\")\]|]+", re.IGNORECASE)
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def _text(value: Any, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def on_tsia(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in HOSTS)


def finding(raw: Any) -> dict[str, Any] | None:
    """One finding as the slot keeps it, or None when it has no tsia.com address or no title."""
    if not isinstance(raw, dict):
        return None
    url = _text(raw.get("url") or raw.get("link") or raw.get("source_url"), 500)
    title = _text(raw.get("title") or raw.get("headline") or raw.get("name"), 200)
    if not title or not url.startswith(("http://", "https://")) or not on_tsia(url):
        return None
    return {"title": title, "url": url, "summary": _text(raw.get("summary") or raw.get("finding") or raw.get("insight") or raw.get("description"), 600), "stat": _text(raw.get("stat") or raw.get("statistic"), 200), "kept": True}


def _from_text(text: str) -> list[dict[str, Any]]:
    """Text (a table or a list) with tsia.com links in it: one finding per line that has one. A markdown link gives the title; otherwise the line's first words do."""
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        link = _LINK.search(line)
        found = _URL.search(line)
        if not found:
            continue
        url = (link.group(2) if link else found.group(0)).rstrip(".,;")
        rest = _LINK.sub("", line) if link else line.replace(found.group(0), " ")
        cells = [c.strip(" *-#>") for c in re.split(r"\||\s[-–—]\s", rest) if c.strip(" *-#>|")]
        title = (link.group(1) if link else cells[0] if cells else "") or ""
        summary = " ".join(c for c in cells[(0 if link else 1):] if c)
        if item := finding({"title": title.strip(), "url": url, "summary": summary}):
            out.append(item)
    return out


def _listed(output: Any, depth: int = 0) -> tuple[list[Any], list[str]]:
    """(the findings list, the ideas) wherever Studio put them: at the top, under ``output``/``result``/``data``/``response``, or in text."""
    if depth > 3 or output is None:
        return [], []
    if isinstance(output, str):
        start, end = output.find("{"), output.rfind("}")
        if start != -1 and end > start:
            try:
                return _listed(json.loads(output[start : end + 1]), depth + 1)
            except ValueError:
                pass
        return _from_text(output), []
    if isinstance(output, list):
        return output, []
    if isinstance(output, dict):
        ideas = [_text(i if isinstance(i, str) else (i or {}).get("title") if isinstance(i, dict) else "", 240) for i in output.get("ideas") or output.get("content_ideas") or []] if isinstance(output.get("ideas") or output.get("content_ideas"), list) else []
        for key in ("findings", "sources", "results", "items"):
            if isinstance(output.get(key), list):
                return output[key], [i for i in ideas if i]
        for key in ("output", "result", "data", "response", "answer", "text", "message"):
            if output.get(key):
                items, more = _listed(output[key], depth + 1)
                if items or more:
                    return items, [i for i in ideas if i] or more
    return [], []


def findings_in(output: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """(the findings, the ideas) in what Studio answered: tsia.com pages only, repeats dropped, at most MAX_ITEMS."""
    raw, ideas = _listed(output)
    seen: set[str] = set()
    kept: list[dict[str, Any]] = []
    for item in raw:
        found = finding(item)
        if found and found["url"] not in seen:
            seen.add(found["url"])
            kept.append(found)
    return kept[:MAX_ITEMS], ideas[:MAX_IDEAS]


def _content_run(studio: StudioRunRecord) -> uuid.UUID | None:
    value = (studio.request or {}).get("content_run_id")
    return uuid.UUID(str(value)) if value else None


def _note(run: Any, state: dict[str, Any]) -> None:
    brief = run.brief if isinstance(run.brief, dict) else {}
    run.brief = {**brief, KEY: {**(brief.get(KEY) if isinstance(brief.get(KEY), dict) else {}), **state}}


async def build(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What Studio gets: the topic, the one site it may read, and the reply shape. Nothing about a person or an account."""
    topic = _text((studio.request or {}).get("topic"), 200)
    if not topic:
        raise StudioError("The TSIA research needs a topic, and this run has none.")
    return {"run_type": RUN_TYPE, "crm_content_run_id": str(_content_run(studio) or ""), "topic": topic, "domains": list(HOSTS), "instructions": INSTRUCTION, "reply_with_json_only": REPLY, "nothing_is_sent": True}


async def finish(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the answer once (the run is stamped). A failed, partial or empty answer is said on the slot in plain words; nothing is kept that is not on tsia.com."""
    from gtm.modules.content_sequences.models import ContentRunRecord as Run  # noqa: PLC0415 - lazy: this module is imported by the Studio run dispatcher

    studio.status, studio.ended_at, studio.error = status, now, error
    if studio.ingested_at is not None:
        return
    studio.ingested_at = now
    found = _content_run(studio)
    run = await session.get(Run, found) if found else None
    if run is None:
        return
    items, ideas = findings_in(output) if status == "succeeded" else ([], [])
    if status != "succeeded" or not items:
        said = error or ("the answer was only partial and held no usable finding" if partial else "it found no public tsia.com page for this topic")
        _note(run, {"state": "failed", "reason": f"TSIA research did not give any findings ({said.rstrip('.')}). Nothing was spent beyond Studio's own run; run it again, or try a different topic.", "at": now.isoformat(timespec="seconds"), "items": [], "ideas": []})
        return
    note = "Only part of the answer came back." if partial else None
    _note(run, {"state": "done", "reason": note, "at": now.isoformat(timespec="seconds"), "items": items, "ideas": ideas})
    await session.flush()


async def note_failure(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> None:
    """A run that never started: the slot says so at once instead of waiting for an answer that won't come."""
    from gtm.modules.content_sequences.models import ContentRunRecord as Run  # noqa: PLC0415

    found = _content_run(studio)
    run = await session.get(Run, found) if found else None
    if run is not None:
        _note(run, {"state": "failed", "reason": f"TSIA research couldn't start ({studio.error or 'the run did not start'}). Nothing was spent.", "at": now.isoformat(timespec="seconds")})
