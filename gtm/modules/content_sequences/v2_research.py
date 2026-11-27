"""The Studio v2 Research workflow (Mkt v2 Research, slot marketing.agent.research): its input from what the CRM knows and its answer read for the Plan.

IN  (contract, MKT-V2-INPUT-CONTRACT-22NOV): format research, channel, channel_type, step, brief{topic, reader}, source_library[{title, url, summary}], seed_urls[] (up to 3 are fetched), limits{max_keywords 20, max_sources 8}. The topic is the slot's own, else the
channel's "What it is for", else the channel's name; the reader is the slot's, else the channel's persona; the source library is the sources the CRM already holds for the run (only those with an address). Under its 60 000-character limit.
OUT (result): keywords[{keyword, intent, priority, why}], questions[], sources[{title, url, why, in_input}], gaps[], open_questions[]. ``read`` puts it on the answer as ``research`` for content_plan.research_agent (the keyword set, up to 5 suggested themes, the sources).
Nothing here calls Studio, sends or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_plan import topic_sources
from gtm.modules.content_sequences import v2_registry
from gtm.modules.content_sequences.v2_common import LIMITS, Refused, Source, _brief, _head, _text
from gtm.modules.content_sequences.v2_specs import SPECS

NAME = "research"
MAX_THEMES = 5
NO_TOPIC = "Not sent to Studio: the research needs a topic: type one on the slot or fill in the channel's 'What it is for'. Nothing was spent."


def build(src: Source, room: int) -> dict[str, Any]:
    brief = _brief(src)
    topic = brief.get("topic") or _text(src.settings.get("what_for")) or _text(src.channel)  # research is how a topic is found, so a slot with none yet asks about the channel itself
    reader = brief.get("reader") or _text(src.old.get("persona"))
    if not topic:
        raise Refused(NO_TOPIC)
    lib = [{"title": _text(s.get("title")) or s["url"], "url": s["url"], "summary": _text(s.get("summary")) or ""} for s in src.old.get("source_library") or [] if isinstance(s, dict) and _text(s.get("url"))]
    rival = _text(src.brief.get("competitor"))
    theirs = [{"title": f"{rival} (competitor)" if rival else "Competitor", "url": u, "summary": ""} for u in src.brief.get("competitor_urls") or [] if isinstance(u, str) and u.strip().startswith(("http://", "https://"))]  # a comparison page's rival: their own pages first, so the agent fetches them
    found = [w for w in topic_sources.kept_sources(src.brief) if w["url"] not in {t["url"] for t in theirs}]  # Suggest new topics: the Google results and competitor pages the author kept, fetched ahead of the rest
    first = [*theirs, *found]
    lib = [*first, *[s for s in lib if s["url"] not in {t["url"] for t in first}]]
    out = {**_head(SPECS[NAME], src), "brief": {k: v for k, v in {"topic": topic, "reader": reader}.items() if v}, "source_library": lib[:20], "seed_urls": [s["url"] for s in lib[:3]], "limits": dict(LIMITS["research"])}
    return out


def _strings(items: Any, key: str | None = None) -> list[str]:
    out = []
    for item in items if isinstance(items, list) else []:
        text = _text(item.get(key) if isinstance(item, dict) and key else item)
        if text:
            out.append(text)
    return out


def read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """``research`` on the answer when the result is a Research answer (keywords plus questions, sources or gaps); every other result is left alone."""
    if not isinstance(result.get("keywords"), list) or not any(k in result for k in ("questions", "sources", "gaps")):
        return out
    keywords = [{"keyword": _text(k.get("keyword")), "intent": _text(k.get("intent")) or None, "priority": _text(k.get("priority")) or None, "why": _text(k.get("why")) or None} for k in result["keywords"] if isinstance(k, dict) and _text(k.get("keyword"))]
    sources = [{"title": _text(s.get("title")) or _text(s.get("url")), "url": _text(s.get("url")), "why": _text(s.get("why")) or None, "in_input": bool(s.get("in_input"))} for s in result.get("sources") or [] if isinstance(s, dict) and _text(s.get("url"))]
    return {**out, "research": {"keywords": keywords, "questions": _strings(result.get("questions")), "gaps": _strings(result.get("gaps")), "sources": sources, "open_questions": _strings(result.get("open_questions"))}}


v2_registry.register(NAME, build, read, SPECS[NAME])
