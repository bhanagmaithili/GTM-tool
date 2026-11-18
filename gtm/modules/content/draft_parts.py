"""A comparison draft's own parts as the words the website write and the Preview read: the summary table, when to choose each, using them together, and when it was last verified. Pure: no database, no Framer.

The agent keeps these as JSON values next to h1, answer_first and sections[]: summary_table (rows of {criterion, beacon, other, source_url}, or another table shape), when_to_choose_other, when_to_choose_beacon and
use_together (words, or a list), last_verified (an ISO date). Each becomes Markdown here, in this write only: the stored body is never changed. Tolerant of the shapes an agent may use; what cannot be read is left out,
never shown as raw JSON or a Python repr (draft_text.py puts them in the page)."""
from __future__ import annotations

import re
from datetime import date
from typing import Any


def _text(obj: dict[str, Any], names: tuple[str, ...]) -> str:
    for name in names:
        value = obj.get(name)
        if isinstance(value, str):
            return value.strip()
    return ""

_RIVAL_KEYS = ("competitor", "competitor_name", "rival", "other_name")
_TABLE_CELL_BREAK = re.compile(r"\s*\n\s*")


def _cell(value: Any) -> str:
    """One table cell as a line of words: a list becomes 'a; b', a dict 'key: value', anything else its text; a pipe or a line break would break the table."""
    if isinstance(value, list):
        said = "; ".join(_cell(item) for item in value if item not in (None, ""))
    elif isinstance(value, dict):
        said = "; ".join(f"{_humane(str(k))}: {_cell(v)}" for k, v in value.items() if v not in (None, ""))
    else:
        said = "" if value is None else str(value)
    return _TABLE_CELL_BREAK.sub(" ", said.strip()).replace("|", "\\|")


def _humane(key: str) -> str:
    """A key as a heading: when_to_choose -> 'When to choose'."""
    said = " ".join(re.sub(r"[_\-]+", " ", key).split())
    return said[:1].upper() + said[1:]


def _markdown_table(head: list[Any], rows: list[list[Any]]) -> str:
    width = max([len(head), *(len(row) for row in rows)] or [0])
    if not width or not rows:
        return ""
    pad = lambda row: [_cell(c) for c in row] + [""] * (width - len(row))  # noqa: E731
    lines = ["| " + " | ".join(pad(head)) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(pad(row)) + " |" for row in rows]
    return "\n".join(lines)


def _compare_rows(rows: list[Any], rival: str) -> str:
    """The agent's comparison table, rows of {criterion, beacon, other, source_url}: Criterion | Beacon | <the rival, else 'Other'>, and a Source column (a link) only when a row has an address."""
    if not rows or not all(isinstance(r, dict) and r.get("criterion") and ("beacon" in r or "other" in r) for r in rows):
        return ""
    sourced = any(str(r.get("source_url") or "").strip() for r in rows)
    head = ["Criterion", "Beacon", rival or "Other", *(["Source"] if sourced else [])]
    out = []
    for r in rows:
        url = str(r.get("source_url") or "").strip()
        out.append([r.get("criterion"), r.get("beacon"), r.get("other"), *([f"[Source]({url})" if url else ""] if sourced else [])])
    return _markdown_table(head, out)


def _table(value: Any, rival: str = "") -> str:
    """A comparison's summary table as a Markdown table, whatever way the agent wrote it: a Markdown (or plain) string as it is; a list of rows that are dicts (the keys are the columns), a list of lists (the first
    row is the header), {columns|headers, rows}; a dict of name -> value as two columns; a list of strings as bullets. Nothing it cannot read is shown as raw JSON: it is left out."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        head = next((value[k] for k in ("columns", "headers", "header", "head") if isinstance(value.get(k), list)), None)
        rows = next((value[k] for k in ("rows", "data", "body") if isinstance(value.get(k), list)), None)
        if rows is not None:
            if said := _compare_rows(rows, rival):
                return said
            if rows and all(isinstance(r, dict) for r in rows):
                head = head or list(dict.fromkeys(k for r in rows for k in r))
                return _markdown_table([_humane(str(h)) for h in head], [[r.get(h, r.get(re.sub(r"[\s-]+", "_", str(h).strip().lower()), "")) for h in head] for r in rows])
            if rows and all(isinstance(r, list) for r in rows):
                return _markdown_table(head or rows[0], rows if head else rows[1:])
        scalars = {k: v for k, v in value.items() if not isinstance(v, (dict, list)) or isinstance(v, list)}
        return _markdown_table(["", ""], [[_humane(str(k)), v] for k, v in scalars.items()]) if scalars else ""
    if isinstance(value, list):
        if said := _compare_rows(value, rival):
            return said
        if value and all(isinstance(r, dict) for r in value):
            head = list(dict.fromkeys(k for r in value for k in r))
            return _markdown_table([_humane(str(h)) for h in head], [[r.get(h, "") for h in head] for r in value])
        if value and all(isinstance(r, list) for r in value):
            return _markdown_table(value[0], value[1:])
        return _bullets(value)
    return ""


def _bullets(value: Any) -> str:
    """A part written as words, a list of strings, a list of {text|point|title+body} or a dict of name -> words: the words, or one bullet each."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        inner = next((value[k] for k in ("items", "points", "bullets", "reasons", "list") if isinstance(value.get(k), list)), None)
        if inner is not None:
            return _bullets(inner)
        return "\n".join(f"- **{_humane(str(k))}:** {_cell(v)}" for k, v in value.items() if v not in (None, ""))
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict):
                words = _text(item, ("text", "point", "body", "description", "summary"))
                title = _text(item, ("title", "heading", "name", "label"))
                said = f"**{title}:** {words}" if title and words else words or title or _cell(item)
            else:
                said = _cell(item)
            if said:
                out.append(said if said.startswith(("- ", "* ")) else f"- {said}")
        return "\n".join(out)
    return "" if value is None else str(value).strip()


def _rival(obj: dict[str, Any]) -> str:
    return next((str(obj[k]).strip() for k in _RIVAL_KEYS if isinstance(obj.get(k), str) and obj[k].strip()), "")


def _on(value: str) -> str:
    """An ISO date (2026-11-18) as '18 Nov 2026'; anything else as it was written."""
    try:
        day = date.fromisoformat(value.strip()[:10])
    except ValueError:
        return value.strip()
    return f"{day.day} {day.strftime('%b %Y')}"


def comparison_parts(obj: dict[str, Any], named: str = "") -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    """A comparison draft's own parts as (lead, tail) sections: the summary table follows the answer; when to choose the other option and Beacon, using them together and the date it was last verified follow the
    sections. A part the draft does not have is simply absent."""
    rival = _rival(obj) or " ".join((named or "").split())
    lead = []
    if words := _table(obj.get("summary_table"), rival):
        lead.append(("At a glance", words))
    tail = []
    for key, heading in (("when_to_choose_other", f"When to choose {rival}" if rival else "When to choose the other option"), ("when_to_choose_beacon", "When to choose Beacon"), ("use_together", "Using them together")):
        if words := _bullets(obj.get(key)):
            tail.append((heading, words))
    verified = obj.get("last_verified")
    verified = verified.get("date") or verified.get("on") if isinstance(verified, dict) else verified
    if isinstance(verified, (str, int, float)) and str(verified).strip():
        tail.append(("", f"Last verified: {_on(str(verified))}"))
    return tuple(lead), tuple(tail)

