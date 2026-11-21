"""An agent's structured page draft as the words and fields the website (Framer) routes need. Pure: no database, no Framer, no sending.

The agent keeps its page, comparison page or article as JSON in the piece's body (h1, answer_first, sections[], faq[], cta, slug, meta_title, meta_description). The Framer builders take plain
Markdown text plus the piece's own meta and address fields, so this turns one into the other, in this Framer write only: the stored body is never changed.

- Text: the answer first, then each section as a heading and its words (no h1: the page's Title carries it), then the call to action. The FAQ goes in once, last, as a "## FAQ" section with a
  ### heading per question, which the builders already split into the FAQ field (or an article's FAQ Question/Answer 1..5). A section the agent headed FAQ is left out when faq[] has pairs.
- Source tags such as [S:fact:<id>] are for the Checker and the source list; they are taken out of every word that goes to the website (strip_source_tags).
- A call to action (cta_blocks: {position, text, route}) is placed by its position (loosely read) and said once: not again when its sentence is already in the page. Its route is a link only when it is an address or a path, or when an admin has
  given the route name an https address in the Framer slot's non-secret "cta_links" setting, one JSON object (never guessed); the first place the sentence stands then becomes the link.
- A call-to-action block that names NO route at all links to the optional "default" address of the same cta_links setting (DEFAULT_LINK); without that key it is words only. Never guessed.
- An ARTICLE's closing "Request a demo" line (the article's own words have no call-to-action block) links to the "demo_request" address from the same cta_links setting: only the last
  paragraph before the FAQ, only the "Request/Book a demo" words, only when the admin has given demo_request an address, and never when those words already sit in a link (link_closing_demo).
- A link the agent wrote to a route NAME (a Markdown link or HTML anchor to /demo_request, demo_request or #demo_request) is not an address of ours: it becomes a link to the admin's address for that route, or, with no address,
  plain words with no link (rewrite_symbolic_links, run on every kind and on plain-text bodies). Any other link is left exactly as it is.
- Meta title, meta description and address end come from the draft when the piece's own fields are empty (view), so the author sees them on the piece and can still write their own.
- A body that is not a JSON draft (plain text) passes through exactly as it is.
Tolerant of the key names the agent uses, as the Preview's parseDraft.ts is.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from typing import Any

from gtm.modules.content.draft_parts import comparison_parts
from gtm.modules.content.draft_placeholders import strip_link_placeholders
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
_LATE_WORDS = ("end", "bottom", "last", "footer", "close", "closing")  # a position that says one of these goes last; any other not matched below goes last too
_EARLY_WORDS = ("top", "start", "intro", "beginning", "answer", "first", "header", "after_intro")  # these go right after the answer ("Top of page", "After intro", "after_answer")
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
    cta_blocks: tuple[tuple[str, str, str], ...]  # (position, text, route)
    sections: tuple[tuple[str, str], ...]
    faq: tuple[tuple[str, str], ...]
    lead: tuple[tuple[str, str], ...] = ()  # a comparison's own parts that follow the answer (the summary table), as (heading, words)
    tail: tuple[tuple[str, str], ...] = ()  # and those that follow the sections: when to choose each, using them together, last verified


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
    """A call to action written as one string. One written as an OBJECT ({text, route}) is a block (_cta_blocks), so its route is read."""
    for name in _CTA:
        value = obj.get(name)
        if isinstance(value, str):
            return value.strip()
    return ""


def _early(position: str) -> bool:
    """Loose: 'End of page' goes last, 'Top of page', 'After intro' or 'after_answer' go right after the answer; anything else (or nothing) goes last. Never raises."""
    said = re.sub(r"[^a-z0-9]+", "_", str(position or "").lower()).strip("_")
    parts = set(said.split("_"))
    if any(word in parts for word in _LATE_WORDS):
        return False
    return any(word in said for word in _EARLY_WORDS)


def _address(route: str) -> str | None:
    """The route as an address (https://… or a /path), or None when it is a symbolic name such as demo_request."""
    return route if re.match(r"^(?:https?://|/(?!/))\S+$", route) else None


# Optional key of the admin's cta_links: the address for a call-to-action block that names NO route at all. Never filled in by us; without it such a block is words only.
DEFAULT_LINK = "default"
LINKS_EXAMPLE = '{"demo_request": "https://www.beacon.li/contact-us"}'
_HTTPS = re.compile(r"^https://[^\s/$.?#][^\s]*$", re.IGNORECASE)


def check_link_names(cta_links: str | None) -> str | None:
    """Plain words about what is wrong with the admin's 'Link for CTA button names', or None when it is fine (or empty). It is one JSON object: each key a route name the agent uses, each value a full https:// address."""
    text = (cta_links or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError as error:
        return f"Link for CTA button names must be a JSON object such as {LINKS_EXAMPLE}. This is not valid JSON ({error})."
    if not isinstance(data, dict):
        return f"Link for CTA button names must be a JSON object such as {LINKS_EXAMPLE}, not a list or a single value."
    for name, address in data.items():
        if not str(name).strip():
            return "Each button name (the part before the colon) needs a name, such as demo_request."
        if not isinstance(address, str) or not _HTTPS.match(address.strip()):
            return f'The link for "{name}" must be a full https:// address (not http://, a path such as /demo, or javascript:). Got: {address if isinstance(address, str) else type(address).__name__}.'
    return None


def link_map(cta_links: str | None) -> dict[str, str]:
    """The admin's 'Link for CTA button names' as {route name: https address}, names read without case or spaces. Anything that does not pass check_link_names gives no links at all (never a guess)."""
    if check_link_names(cta_links) or not (cta_links or "").strip():
        return {}
    return {re.sub(r"[\s-]+", "_", str(name).strip().lower()): address.strip() for name, address in json.loads(cta_links or "").items()}


def _cta_blocks(obj: dict[str, Any]) -> tuple[tuple[str, str, str], ...]:
    out = []
    blocks = _items(obj, _CTA_BLOCKS) + [value for name in _CTA if isinstance(value := obj.get(name), dict)]  # cta_blocks[], then a cta object ({text, route}) as one more block
    for block in blocks:
        words = _words(block, ("text", "label", "title"))
        if words and not any(_norm(words) == _norm(said) for _, said, _ in out):
            out.append((str(block.get("position") or "").strip(), words, str(block.get("route") or block.get("url") or block.get("href") or "").strip()))
    return tuple(out)


def _norm(words: str) -> str:
    """For comparing a sentence with the page's words: no source tags, lower case, spaces collapsed, end punctuation ignored."""
    return " ".join(strip_source_tags(words).lower().split()).strip(" .!?:;,")


def _flat(text: str) -> str:
    """The page's words with every link taken to its label (so a sentence linked in the page still counts as said there)."""
    return re.sub(r"</?a\b[^>]*>", "", re.sub(r"\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text or ""), flags=re.IGNORECASE)


def _sentence_pattern(words: str) -> re.Pattern[str]:
    """The sentence as it may stand in the text: any case, any spacing, not already inside a link's label."""
    core = " ".join(words.split()).strip(" .!?:;,")
    return re.compile(r"(?<!\[)" + r"\s+".join(re.escape(piece) for piece in core.split(" ")), re.IGNORECASE)


def parse(body: str | None, rival: str | None = None) -> Draft | None:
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
    lead, tail = comparison_parts(data, rival or "")
    return Draft(h1, answer, _words(data, _META_TITLE), _words(data, _META_DESCRIPTION), _words(data, _SLUG), _cta(data), _cta_blocks(data), sections, faq, lead, tail)


def _is_faq_heading(heading: str) -> bool:
    return bool(_FAQ_WORDS.match(heading or ""))


def _key(route: str) -> str:
    return re.sub(r"[\s-]+", "_", route.strip().lower())


# Route names the agents write as a link target instead of an address (demo_request first). Not an address of ours: a link to one is rewritten to the admin's address, or taken off (rewrite_symbolic_links).
SYMBOLIC_ROUTES = ("demo_request",)


def symbolic(target: str | None) -> str | None:
    """The route name when a link target is one of SYMBOLIC_ROUTES ('/demo_request', 'demo_request', '#demo_request', a trailing slash, query or fragment, any case); otherwise None."""
    name = re.split(r"[?#]", str(target or "").strip().strip("<>").lstrip("/#"), maxsplit=1)[0].rstrip("/")
    return _key(name) if _key(name) in SYMBOLIC_ROUTES else None


def _link_in(page: list[str], words: str, href: str) -> None:
    """Make the first place the sentence stands in the page's blocks a link (the words stay as they are; a sentence already inside a link is left alone)."""
    pattern = _sentence_pattern(words)
    for index, block in enumerate(page):
        if found := pattern.search(block):
            page[index] = f"{block[: found.start()]}[{found.group(0)}]({href}){block[found.end():]}"
            return


def to_text(draft: Draft, links: dict[str, str] | None = None) -> str:
    """The page's words as the Markdown the Framer builders read. No h1 (the Title carries it); the FAQ exactly once, last.

    A call to action whose sentence is already in the page's words is not said twice. When the admin has given its route name an address (links), the first place the sentence stands becomes the link; with no address it is
    words only. A route that is itself an address or a path links as it is. A symbolic route (demo_request) is never guessed into a link."""
    links = links or {}
    pairs = [(q, a) for q, a in draft.faq if q and a]
    page: list[str] = [draft.answer_first] if draft.answer_first else []
    after_answer = len(page)
    for heading, words in draft.lead:
        page.extend([f"# {heading}", words] if heading else [words])
    for heading, words in draft.sections:
        if _is_faq_heading(heading):
            if pairs:
                continue  # the FAQ field carries it
            page.append("## FAQ")  # no faq[]: the section stays and the builders split it as they always did
            if words:
                page.append(words)
            continue
        if heading:
            page.append(f"# {heading}")
        if words:
            page.append(words)
    for heading, words in draft.tail:
        page.extend([f"# {heading}", words] if heading else [words])
    early: list[str] = []
    late: list[str] = [draft.cta] if draft.cta and _norm(draft.cta) not in _norm(_flat(" ".join(page))) else []
    for position, words, route in draft.cta_blocks:
        name = symbolic(route)
        href = None if name else _address(route)
        href = href or links.get(name or _key(route)) or (links.get(DEFAULT_LINK) if not route else None)
        if _norm(words) and _norm(words) in _norm(_flat(" ".join(page))):  # already in the page: said once, and linked there when there is an address
            if href:
                _link_in(page, words, href)
            continue
        (early if _early(position) else late).append(f"[{words}]({href})" if href else words)
    blocks = [*page[:after_answer], *early, *page[after_answer:], *late]
    if pairs:
        blocks.append("## FAQ")
        for question, answer in pairs:
            blocks.append(f"### {question}\n\n{answer}")
    return strip_source_tags("\n\n".join(blocks))


_MD_LINK = re.compile(r"\[([^\]\n]*)\]\(\s*<?([^)\s>]*)>?(?:\s+\"[^\"\n]*\")?\s*\)")
_HTML_LINK = re.compile(r"<a\s[^>]*?href\s*=\s*[\"']([^\"']*)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)


def rewrite_symbolic_links(text: str, links: dict[str, str] | None) -> str:
    """A link whose target is a route name (a Markdown link or an HTML anchor to /demo_request, demo_request or #demo_request) becomes a link to the admin's address for that route, the words kept. With no address for it
    the link is taken off and the words stay: never a link to a path that is not ours. Every other link, and every word, comes back exactly as it was."""
    if not text:
        return text
    links = links or {}

    def md(found: re.Match[str]) -> str:
        name = symbolic(found.group(2))
        if name is None:
            return found.group(0)
        return f"[{found.group(1)}]({links[name]})" if links.get(name) and found.group(1).strip() else found.group(1)

    def html(found: re.Match[str]) -> str:
        name = symbolic(found.group(1))
        if name is None:
            return found.group(0)
        return f"[{found.group(2).strip()}]({links[name]})" if links.get(name) and found.group(2).strip() else found.group(2)

    return _HTML_LINK.sub(html, _MD_LINK.sub(md, text))


_DEMO_WORDS = re.compile(r"\b(?:request|book|schedule)\s+a\s+demo\b", re.IGNORECASE)
_LINKED = re.compile(r"\[[^\]\n]*\]\([^)\n]*\)|<a\s[^>]*>.*?</a>", re.IGNORECASE | re.DOTALL)  # a Markdown or HTML link, wherever it stands


def link_closing_demo(text: str, links: dict[str, str] | None) -> str:
    """An article's closing "Request a demo" words as a link to the admin's demo_request address.

    Conservative: only when links has demo_request (an address the admin typed, never guessed); only the last paragraph before the FAQ (a heading, a list or a mid-article mention is never touched); only the last
    "request/book a demo" words in it; and never when those words already sit inside a link. Everything else comes back exactly as it was."""
    href = (links or {}).get("demo_request")
    if not href or not text:
        return text
    blocks = text.split("\n\n")
    end = next((i for i, block in enumerate(blocks) if re.match(r"^#{1,6}\s*(?:faqs?|frequently asked questions)\b", block.lstrip(), re.IGNORECASE)), len(blocks))
    last = next((i for i in range(end - 1, -1, -1) if blocks[i].strip()), None)
    if last is None or blocks[last].lstrip().startswith(("#", "-", "*", ">", "|")) or re.match(r"^\s*\d+[.)]\s", blocks[last]):
        return text
    block = blocks[last]
    spans = [m.span() for m in _LINKED.finditer(block)]
    free = [m for m in _DEMO_WORDS.finditer(block) if not any(a <= m.start() < b for a, b in spans)]
    if not free:
        return text
    found = free[-1]
    blocks[last] = f"{block[: found.start()]}[{found.group(0)}]({href}){block[found.end():]}"
    return "\n\n".join(blocks)


def _line(text: str) -> str:
    return " ".join(strip_source_tags(text).split())


def _own_cta(draft: Draft, text: str | None, route: str | None) -> Draft:
    """The piece's own call to action (its cta_text and cta_route fields) replaces the draft's: its words, else the draft's own words; its route, else the draft's route. Nothing is added when there are no words at all."""
    words = (text or "").strip() or draft.cta or next((w for _, w, _ in draft.cta_blocks if w), "")
    if not words:
        return draft
    old = next((r for _, w, r in draft.cta_blocks if r), "")
    return replace(draft, cta="", cta_blocks=(("end", words, (route or "").strip() or old),))


def _plain_cta(text: str, words: str | None, route: str | None, links: dict[str, str]) -> str:
    """A plain-text body gets the piece's call to action as a closing line, said once, linked only when its route is an address or one the admin mapped."""
    said = (words or "").strip()
    if not said or _norm(said) in _norm(_flat(text)):
        return text
    name = symbolic(route)
    href = None if name else _address((route or "").strip())
    href = href or links.get(name or _key(route or "")) or None
    return f"{text.rstrip()}\n\n" + (f"[{said}]({href})" if href else said)


def view(body: str | None, meta_title: str | None, meta_description: str | None, slug: str | None, cta_links: str | None = None, kind: str | None = None, rival: str | None = None, cta_text: str | None = None, cta_route: str | None = None) -> View:
    """The text to send and the effective meta and address: the piece's own fields win; an empty one is taken from the draft. A plain-text body comes back as it is, with the piece's own fields only.

    rival is the competitor's name the author typed (a comparison's table column and 'When to choose …' heading); kind is the piece's kind: for an article its closing "Request a demo" words are linked when the admin has mapped demo_request (link_closing_demo); no other kind is touched."""
    own = (meta_title or "", meta_description or "", slug or "")
    draft = parse(body, rival)
    links = link_map(cta_links)
    if draft is not None and (cta_text or cta_route):
        draft = _own_cta(draft, cta_text, cta_route)  # the piece's own call to action wins over the draft's
    if draft is None:
        text = rewrite_symbolic_links(body or "", links)
        text = _plain_cta(text, cta_text, cta_route, links) if cta_text else text
        text = link_closing_demo(text, links) if kind == "article" else text
        return View(strip_link_placeholders(text), *own, structured=False)
    text = rewrite_symbolic_links(to_text(draft, links), links)
    if kind == "article":
        text = link_closing_demo(text, links)
    return View(strip_link_placeholders(text), own[0] or _line(draft.meta_title)[:120], own[1] or _line(draft.meta_description), own[2] or (make_slug(draft.slug) if draft.slug else ""), structured=True)
