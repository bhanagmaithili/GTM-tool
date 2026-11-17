"""The FAQ of an article, split into question and answer pairs for the website (Blog articles, A3-2). Derived from the text, never stored and never changing it.

The section starts at a heading line that says FAQ (or "Frequently asked questions", any level 2 or 3 heading, "## FAQ" in practice) and runs to the next heading of the same or a higher level. Inside it a question is a sub-heading, a line that is all bold,
or a line starting "Q:" / "Q."; its answer is the text after it (an "A:" lead is dropped) up to the next question. A pair with no question or no answer is skipped; at most five are returned; code fences are ignored; with no such section the list is empty.
"""
from __future__ import annotations

import re

MAX_ITEMS = 5
FAQ_HEADING = re.compile(r"^(#{2,3})\s*(?:faqs?|frequently asked questions)\s*[:?]?\s*#*\s*$", re.IGNORECASE)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
BOLD_LINE = re.compile(r"^(?:\*\*|__)(.+?)(?:\*\*|__)\s*$")
Q_LEAD = re.compile(r"^Q\s*[:.)]\s*(.+)$", re.IGNORECASE)
A_LEAD = re.compile(r"^A\s*[:.)]\s*", re.IGNORECASE)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`]+", "", text)).strip()


def _question_of(line: str, level: int) -> str | None:
    """The question this line asks, or None when it is not a question marker."""
    if (found := HEADING.match(line)) and len(found.group(1)) > level:
        return _plain(found.group(2))
    if found := BOLD_LINE.match(line):
        return _plain(found.group(1))
    if found := Q_LEAD.match(line):
        return _plain(found.group(1))
    return None


def split(body: str | None) -> list[dict[str, str]]:
    """Up to five {question, answer} pairs from the article's FAQ section; [] when it has none."""
    lines = (body or "").splitlines()
    level, start, fenced = 0, None, False
    for i, line in enumerate(lines):
        if line.strip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (found := FAQ_HEADING.match(line.strip())):
            level, start = len(found.group(1)), i + 1
            break
    if start is None:
        return []
    items: list[dict[str, str]] = []
    question, answer, fenced = None, [], False

    def close() -> None:
        text = "\n".join(answer).strip()
        if question and text:
            items.append({"question": question[:300], "answer": A_LEAD.sub("", text, count=1).strip()})

    for line in lines[start:]:
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fenced = not fenced
            answer.append(line)
            continue
        if not fenced:
            heading = HEADING.match(stripped)
            if heading and len(heading.group(1)) <= level:
                break  # the next section of the article
            if (asked := _question_of(stripped, level)) is not None:
                close()
                question, answer = asked, []
                continue
        if question is not None:
            answer.append(line)
    close()
    return items[:MAX_ITEMS]
