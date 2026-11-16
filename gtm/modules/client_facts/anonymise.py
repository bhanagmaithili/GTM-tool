"""The guard for an anonymised fact: its customer's name never leaves in text built from facts (a Studio run's facts, the Brief agent's payload). Pure functions; nothing is sent."""
from __future__ import annotations

import re
from typing import Any

GENERIC = "a customer"  # what stands in for the name
_TRAILING = {"inc", "ltd", "llc", "corp", "co", "pvt", "private", "limited", "technologies", "technology", "tech", "solutions", "systems", "group", "hr", "digital", "software", "labs", "india", "global"}


def names_for(*raw: str | None) -> list[str]:
    """Every way the customer is likely to be written: the full name, and the name without its trailing company words ("Keka HR" also gives "Keka"). Longest first."""
    found: set[str] = set()
    for name in raw:
        words = (name or "").replace(",", " ").split()
        while words:
            variant = " ".join(words).strip(" .")
            if len(variant) >= 3:
                found.add(variant)
            if words[-1].strip(".").lower() not in _TRAILING:
                break
            words = words[:-1]
    return sorted(found, key=len, reverse=True)


def _pattern(names: list[str]) -> re.Pattern[str] | None:
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(n) for n in names) + r")(?!\w)", re.IGNORECASE) if names else None


def scrub(text: str | None, names: list[str], replacement: str = GENERIC) -> str | None:
    """The text with each way of writing the customer's name replaced by a neutral phrase (the fact's own anonymised name when it has one)."""
    pattern = _pattern(names)
    return pattern.sub(lambda _: replacement, text) if text and pattern else text


def mentions(text: str | None, names: list[str]) -> bool:
    pattern = _pattern(names)
    return bool(text and pattern and pattern.search(text))


def scrub_deep(value: Any, hidden: list[str] | dict[str, str]) -> Any:
    """Every text inside a payload (dicts, lists, strings), scrubbed. ``hidden`` is the names to hide, or a map from each name (lower case) to what replaces it. The last line of defence before anything leaves for Studio."""
    mapping = {n.lower(): GENERIC for n in hidden} if isinstance(hidden, list) else {n.lower(): said for n, said in hidden.items()}
    pattern = _pattern(sorted(mapping, key=len, reverse=True))
    if pattern is None:
        return value

    def walk(item: Any) -> Any:
        if isinstance(item, str):
            return pattern.sub(lambda m: mapping.get(m.group(0).lower(), GENERIC), item)
        if isinstance(item, dict):
            return {key: walk(inner) for key, inner in item.items()}
        if isinstance(item, list):
            return [walk(inner) for inner in item]
        return item

    return walk(value)
