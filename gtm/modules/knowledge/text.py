"""Turning a document into searchable passages: clean text, headings, chunks, Google links and PDFs."""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

TARGET = 1200  # characters a passage aims for
LONGEST = 2000  # a single paragraph longer than this is cut
HEADING_MAX = 90

_BLANKS = re.compile(r"\n{3,}")
_TRAILING = re.compile(r"[ \t]+\n")
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
_GOOGLE = re.compile(r"https?://(?:docs|drive)\.google\.com/(?:(document|spreadsheets|presentation|file)/d/|open\?id=)([A-Za-z0-9_-]{10,})")


@dataclass(frozen=True)
class Passage:
    heading: str | None
    body: str


def clean(text: str) -> str:
    """Plain text with Windows line ends, trailing spaces and runs of blank lines removed."""
    tidy = _TRAILING.sub("\n", (text or "").replace("\r\n", "\n").replace("\r", "\n").replace(" ", " "))
    return _BLANKS.sub("\n\n", tidy).strip()


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def words(text: str) -> int:
    return len(text.split())


def _heading(block: str) -> str | None:
    """A block that is one short line with no closing punctuation reads as a heading ("Day 4 · Who to target")."""
    line = block.strip()
    if "\n" in line:
        return None
    match = _MARKDOWN_HEADING.match(line)
    if match:
        return match.group(1).strip()
    if len(line) > HEADING_MAX or len(line.split()) > 12 or line.endswith((".", ",", ";", ":", "?", "!", ")", '"')):
        return None
    return line if line[:1].isupper() or line[:1].isdigit() else None


def _pieces(block: str) -> list[str]:
    """A paragraph, cut at sentence ends when it's longer than a passage should be."""
    if len(block) <= LONGEST:
        return [block]
    out, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", block):
        if current and len(current) + len(sentence) + 1 > TARGET:
            out.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
        while len(current) > LONGEST:
            out.append(current[:LONGEST])
            current = current[LONGEST:]
    return [*out, current] if current else out


def passages(text: str) -> list[Passage]:
    """The document cut into passages of about TARGET characters, each under the nearest heading above it."""
    out: list[Passage] = []
    heading: str | None = None
    used = True  # whether anything was stored under the current heading
    current: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal current, size, used
        if current:
            out.append(Passage(heading, "\n\n".join(current)))
            used = True
        current, size = [], 0

    def keep_bare_heading() -> None:
        # A heading nothing followed (or a one-line document) still has words worth finding.
        if heading and not used:
            out.append(Passage(None, heading))

    for block in (b.strip() for b in clean(text).split("\n\n")):
        if not block:
            continue
        title = _heading(block)
        if title:
            # A new section starts a new passage once the current one has some substance.
            if size >= TARGET * 0.4 or not current:
                flush()
                keep_bare_heading()
                heading, used = title, False
                continue
            current.append(block)
            size += len(block)
            continue
        for piece in _pieces(block):
            if current and size + len(piece) > TARGET:
                flush()
            current.append(piece)
            size += len(piece) + 2
    flush()
    keep_bare_heading()
    return out


def google_file(url: str) -> str | None:
    """The file id in a Google Docs, Sheets, Slides or Drive link, or None when it isn't one."""
    match = _GOOGLE.search(url or "")
    return match.group(2) if match else None


def pdf_text(data: bytes) -> str:
    """The text layer of a PDF; empty for a scanned one."""
    import pdfplumber  # imported when a PDF arrives; it's slow to load

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return clean("\n\n".join(page.extract_text() or "" for page in pdf.pages))
