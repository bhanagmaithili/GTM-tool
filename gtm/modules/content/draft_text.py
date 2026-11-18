"""An agent's structured page draft as the words and fields the website (Framer) routes need. Pure: no database, no Framer, no sending.

The agent keeps its page, comparison page or article as JSON in the piece's body (h1, answer_first, sections[], faq[], cta, slug, meta_title, meta_description). The Framer builders take plain
Markdown text plus the piece's own meta and address fields, so this turns one into the other, in this Framer write only: the stored body is never changed.

- Text: the answer first, then each section as a heading and its words (no h1: the page's Title carries it), then the call to action. The FAQ goes in once, last, as a "## FAQ" section with a
  ### heading per question, which the builders already split into the FAQ field (or an article's FAQ Question/Answer 1..5). A section the agent headed FAQ is left out when faq[] has pairs.
- Source tags such as [S:fact:<id>] are for the Checker and the source list; they are taken out of every word that goes to the website (strip_source_tags).
- Meta title, meta description and address end come from the draft when the piece's own fields are empty (view), so the author sees them on the piece and can still write their own.
- A body that is not a JSON draft (plain text) passes through exactly as it is.
Tolerant of the key names the agent uses, as the Preview's parseDraft.ts is.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from gtm.modules.marketing_assets.service import slug as make_slug

_TAG_AFTER = re.compile(r"[ \t]*\[S:[^\]\n]*\]")  # " claim [S:fact:ab12]." -> " claim."
_TAG_LINE_START = re.compile(r"(?m)^\[S:[^\]\n]*\][ \t]*")
_FAQ_WORDS = re.compile(r"^\s*(?:faqs?|frequently asked questions)\s*[?:]?\s*$", re.IGNORECASE)

_H1 = ("h1", "title", "headline")
_ANSWER = ("answer_first", "answer", "intro", "summary")
_META_TITLE = ("meta_title", "seo_title")
_META_DESCRIPTION = ("meta_description", "seo_description")
_SLUG = ("slug",)
_CTA = ("cta", "call_to_action")
_CTA_BLOCKS = ("cta_blocks", "ctas")  # a list of {position, text, route}
_EARLY = ("top", "start", "intro", "after_answer", "after_intro", "after_answer_first")  # these go right after the answer; any other position (end, bottom, none) goes last
_SECTIONS = ("sections", "body_sections")
_SECTION_HEAD = ("heading", "title", "h2")
_SECTION_BODY = ("body_md", "body", "text", "content")
_FAQS = ("faq", "faqs")
_FAQ_Q = ("question", "q")
_FAQ_A = ("answer", "a")


def strip_source_tags(text: str | None) -> str:
    """The words without their [S:fact:<id>] source tags (and the space left before them). Other square brackets and links are not touched."""
    out = _TAG_LINE_START.sub("", text or "")
    return _TAG_AFTER.sub("", out)


@dataclass(frozen=True)
class Draft:
    """What a structured draft says, read into plain fields (sections as (heading, words), faq as (question, answer))."""

    h1: str
    answer_first: str
    meta_title: str
    meta_description: str
    slug: str
    cta: str
    cta_early: tuple[str, ...]
    cta_late: tuple[str, ...]
    sections: tuple[tuple[str, str], ...]
    faq: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class View:
    """What the Framer write and the piece's publish block read: the text (Markdown), the effective meta and address, and whether the body was a structured draft."""

    text: str
    meta_title: str
    meta_description: str
    slug: str
    structured: bool


def _words(obj: dict[str, Any], names: tuple[str, ...]) -> str:
    for name in names:
        value = obj.get(name)
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, dict):
            return str(value.get("text") or value.get("label") or "").strip()
    return ""


def _items(obj: dict[str, Any], names: tuple[str, ...]) -> list[dict[str, Any]]:
    for name in names:
        if isinstance(obj.get(name), list):
            return [item for item in obj[name] if isinstance(item, dict)]
    return []


def _cta(obj: dict[str, Any]) -> str:
    for name in _CTA:
        value = obj.get(name)
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, dict):
            words = str(value.get("text") or value.get("label") or "").strip()
            url = str(value.get("url") or value.get("href") or "").strip()
            return f"[{words}]({url})" if words and url else words
    return ""


def _link(words: str, route: str) -> str:
    """The call to action as words, linked when its route is an address (https://...) or a path (/contact); anything else stays words."""
    return f"[{words}]({route})" if words and re.match(r"^(?:https?://|/(?!/))\S+$", route) else words


def _cta_blocks(obj: dict[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(the calls to action that go right after the answer, the ones that go last), from cta_blocks [{position, text, route}]."""
    early: list[str] = []
    late: list[str] = []
    for block in _items(obj, _CTA_BLOCKS):
        words = _words(block, ("text", "label", "title"))
        if not words:
            continue
        line = _link(words, str(block.get("route") or block.get("url") or block.get("href") or "").strip())
        (early if str(block.get("position") or "").strip().lower().replace(" ", "_").replace("-", "_") in _EARLY else late).append(line)
    return tuple(early), tuple(late)


def parse(body: str | None) -> Draft | None:
    """The draft, or None when the body is not a JSON draft (plain text, or JSON with nothing a page is made of)."""
    text = (body or "").strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    sections = tuple((_words(s, _SECTION_HEAD), _words(s, _SECTION_BODY)) for s in _items(data, _SECTIONS))
    faq = tuple((_words(f, _FAQ_Q), _words(f, _FAQ_A)) for f in _items(data, _FAQS))
    h1, answer = _words(data, _H1), _words(data, _ANSWER)
    if not sections and not h1 and not answer and not faq:
        return None
    early, late = _cta_blocks(data)
    return Draft(h1, answer, _words(data, _META_TITLE), _words(data, _META_DESCRIPTION), _words(data, _SLUG), _cta(data), early, late, sections, faq)


def _is_faq_heading(heading: str) -> bool:
    return bool(_FAQ_WORDS.match(heading or ""))


def to_text(draft: Draft) -> str:
    """The page's words as the Markdown the Framer builders read. No h1 (the Title carries it); the FAQ exactly once, last."""
    pairs = [(q, a) for q, a in draft.faq if q and a]
    blocks: list[str] = []
    if draft.answer_first:
        blocks.append(draft.answer_first)
    blocks.extend(draft.cta_early)
    for heading, words in draft.sections:
        if _is_faq_heading(heading):
            if pairs:
                continue  # the FAQ field carries it
            blocks.append("## FAQ")  # no faq[]: the section stays and the builders split it as they always did
            if words:
                blocks.append(words)
            continue
        if heading:
            blocks.append(f"# {heading}")
        if words:
            blocks.append(words)
    if draft.cta:
        blocks.append(draft.cta)
    blocks.extend(draft.cta_late)
    if pairs:
        blocks.append("## FAQ")
        for question, answer in pairs:
            blocks.append(f"### {question}\n\n{answer}")
    return strip_source_tags("\n\n".join(blocks))


def _line(text: str) -> str:
    return " ".join(strip_source_tags(text).split())


def view(body: str | None, meta_title: str | None, meta_description: str | None, slug: str | None) -> View:
    """The text to send and the effective meta and address: the piece's own fields win; an empty one is taken from the draft. A plain-text body comes back as it is, with the piece's own fields only."""
    own = (meta_title or "", meta_description or "", slug or "")
    draft = parse(body)
    if draft is None:
        return View(body or "", *own, structured=False)
    return View(to_text(draft), own[0] or _line(draft.meta_title)[:120], own[1] or _line(draft.meta_description), own[2] or (make_slug(draft.slug) if draft.slug else ""), structured=True)
