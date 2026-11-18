"""A page's approved text as HTML for the website (Framer "Formatted text"). Pure: it changes the form of the words, never the words.

Reads the plain text people write in the CRM: headings (# ## ###), paragraphs, **bold**, *italic*, `code`, [label](url) links and bare addresses, bullet and numbered lists,
> quotes, | tables |, ![alt](url) images on a line of their own, and --- rules. Everything else is escaped: raw HTML and scripts come out as text.
Links keep the address the author wrote (nothing is tracked, added or removed). Only http(s), mailto and same-site (/...) addresses become links; any other address stays words.

The page's own title is the website's title field, so the body's # is the first level below it: # gives <h2>, ## gives <h3>, ### gives <h4>.
"""
from __future__ import annotations

import html
import re

_PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}")
_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^\s*(\d{1,3})[.)]\s+(.*)$")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_IMAGE = re.compile(r"^\s*!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_INLINE = re.compile(
    r"`(?P<code>[^`]+)`"
    r"|\[(?P<label>[^\]]+)\]\(\s*<?(?P<href>[^)\s>]+)>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|(?<![*\w])\*(?P<em>[^*\s][^*]*?)\*(?![*\w])"
    r"|(?P<url>https?://[^\s<>\"']+)"
)
_SAFE_HREF = re.compile(r"^(?:https?://|mailto:|/(?!/))", re.IGNORECASE)


_FAQ_HEADING = re.compile(r"^##\s+(?:faqs?|frequently asked questions)\s*#*\s*$", re.IGNORECASE)
_ANY_H1_H2 = re.compile(r"^#{1,2}\s+\S")


def split_faq(text: str) -> tuple[str, str]:
    """(the text without its "## FAQ" section, the section's own text without its heading). The section runs to the next # or ## heading or the end. No such section: (text, "")."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start = next((i for i, line in enumerate(lines) if _FAQ_HEADING.match(line.strip())), None)
    if start is None:
        return text or "", ""
    end = next((j for j in range(start + 1, len(lines)) if _ANY_H1_H2.match(lines[j])), len(lines))
    faq = "\n".join(lines[start + 1 : end]).strip()
    body = "\n".join(lines[:start] + lines[end:]).strip()
    return body, faq


_MARKS = [(re.compile(r"\[([^\]]+)\]\(\s*<?[^)\s>]+>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)"), r"\1"), (re.compile(r"\*\*(.+?)\*\*"), r"\1"), (re.compile(r"(?<![*\w])\*([^*\s][^*]*?)\*(?![*\w])"), r"\1"), (re.compile(r"`([^`]+)`"), r"\1")]
_Q_LINE = re.compile(r"^Q[:.]\s*(.+)$", re.IGNORECASE)
_A_LINE = re.compile(r"^A[:.]\s*(.*)$", re.IGNORECASE)
_BOLD_Q = re.compile(r"^\*\*(.+?)\*\*\s*(.*)$")


def plain(text: str) -> str:
    """The words without Markdown marks (links keep their words, bold and italic lose their stars): for fields that hold plain text."""
    out = text or ""
    for pattern, replacement in _MARKS:
        out = pattern.sub(replacement, out)
    return " ".join(out.split())


def faq_pairs(faq: str) -> list[tuple[str, str]]:
    """(question, answer) pairs from a FAQ section's text, in order. Three ways to write one: a ### heading with its answer under it; a paragraph that starts with **the question** and goes on with the answer (or has it in the next paragraph);
    or Q: and A: lines. Anything that is not a pair is left out."""
    lines = [line.rstrip() for line in (faq or "").replace("\r\n", "\n").split("\n")]
    pairs: list[tuple[str, str]] = []
    if any(line.startswith("### ") for line in lines):
        question, answer = "", []
        for line in [*lines, "### "]:
            if line.startswith("### "):
                if question and (words := plain(" ".join(answer))):
                    pairs.append((question, words))
                question, answer = plain(line[4:]), []
            elif question:
                answer.append(line)
        return pairs
    blocks = [block for block in "\n".join(lines).split("\n\n") if block.strip()]
    i = 0
    while i < len(blocks):
        block = " ".join(part.strip() for part in blocks[i].split("\n"))
        if (q := _Q_LINE.match(block.split(" A:")[0].strip() if " A:" in block else block)) and (" A:" in block or (i + 1 < len(blocks) and _A_LINE.match(blocks[i + 1].strip()))):
            answer = block.split(" A:", 1)[1] if " A:" in block else _A_LINE.match(blocks[i + 1].strip()).group(1)  # type: ignore[union-attr]
            pairs.append((plain(q.group(1)), plain(answer)))
            i += 1 if " A:" in block else 2
            continue
        if bold := _BOLD_Q.match(block):
            answer = bold[2] or (" ".join(blocks[i + 1].split()) if i + 1 < len(blocks) and not blocks[i + 1].lstrip().startswith("**") else "")
            if plain(answer):
                pairs.append((plain(bold[1]), plain(answer)))
                i += 1 if bold[2] else 2
                continue
        i += 1
    return pairs


def placeholders(text: str) -> list[str]:
    """Every {{...}} still in the text: a page that has one is not finished."""
    return _PLACEHOLDER.findall(text or "")


def _href(url: str) -> str | None:
    return html.escape(url, quote=True) if _SAFE_HREF.match(url) else None


def _link(url: str, words_html: str) -> str:
    href = _href(url)
    return f'<a href="{href}">{words_html}</a>' if href else words_html


def inline(text: str) -> str:
    """One line's words: bold, italic, code and links; everything else escaped."""
    out: list[str] = []
    last = 0
    for found in _INLINE.finditer(text):
        out.append(html.escape(text[last : found.start()]))
        last = found.end()
        if found["code"] is not None:
            out.append(f"<code>{html.escape(found['code'])}</code>")
        elif found["label"] is not None:
            out.append(_link(found["href"], inline(found["label"])))
        elif found["bold"] is not None:
            out.append(f"<strong>{inline(found['bold'])}</strong>")
        elif found["em"] is not None:
            out.append(f"<em>{inline(found['em'])}</em>")
        else:
            url = found["url"].rstrip(".,;:!?)")  # a full stop after an address is the sentence's
            out.append(_link(url, html.escape(url)))
            last = found.start() + len(url)
    out.append(html.escape(text[last:]))
    return "".join(out)


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(lines: list[str]) -> str:
    head, *rows = [_cells(line) for line in lines if not _TABLE_SEPARATOR.match(line)]
    header = "".join(f"<th>{inline(cell)}</th>" for cell in head)
    body = "".join("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>"


def _list(tag: str, items: list[str], start: str | None) -> str:
    opens = f'<{tag} start="{html.escape(start, quote=True)}">' if start and start != "1" else f"<{tag}>"
    return opens + "".join(f"<li>{inline(item)}</li>" for item in items) + f"</{tag}>"


def _is_table_start(lines: list[str], i: int) -> bool:
    return "|" in lines[i] and i + 1 < len(lines) and "|" in lines[i + 1] and bool(_TABLE_SEPARATOR.match(lines[i + 1]))


def render(text: str) -> str:
    """The text as HTML blocks, in order. An empty text gives an empty string."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    words: list[str] = []
    i = 0

    def end_paragraph() -> None:
        if words:
            blocks.append("<p>" + " ".join(inline(w) for w in words) + "</p>")
            words.clear()

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            end_paragraph()
            i += 1
        elif (h := _HEADING.match(line)) and not words:
            blocks.append(f"<h{len(h[1]) + 1}>{inline(h[2])}</h{len(h[1]) + 1}>")
            i += 1
        elif _RULE.match(line) and not words:
            blocks.append("<hr>")
            i += 1
        elif (img := _IMAGE.match(line)) and not words:
            src = _href(img[2])
            blocks.append(f'<p><img src="{src}" alt="{html.escape(img[1], quote=True)}"></p>' if src else f"<p>{html.escape(img[1])}</p>")
            i += 1
        elif _is_table_start(lines, i) and not words:
            j = i
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                j += 1
            blocks.append(_table(lines[i:j]))
            i = j
        elif _BULLET.match(line) and not words:
            items = []
            while i < len(lines) and (b := _BULLET.match(lines[i])):
                items.append(b[1])
                i += 1
            blocks.append(_list("ul", items, None))
        elif _NUMBER.match(line) and not words:
            first = _NUMBER.match(line)
            items = []
            while i < len(lines) and (n := _NUMBER.match(lines[i])):
                items.append(n[2])
                i += 1
            blocks.append(_list("ol", items, first[1] if first else None))
        elif line.lstrip().startswith(">") and not words:
            quoted = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quoted.append(lines[i].lstrip()[1:].strip())
                i += 1
            blocks.append("<blockquote><p>" + " ".join(inline(q) for q in quoted if q) + "</p></blockquote>")
        else:
            words.append(line.strip())
            i += 1
    end_paragraph()
    return "\n".join(blocks)
