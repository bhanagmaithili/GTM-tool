"""Merge fields ({{first_name}} and friends): filled per person, and never sent with one left blank.

An AI piece, ``{{ai: one sentence about their recent work}}``, is a gap in a step's own words that a Studio agent fills for each person
(Rakesh, 14 Nov 2026). The words around it go exactly as written. Here they are only found, numbered and put in place: ``outreach/pieces.py``
asks for them. ``render`` leaves a piece where it is."""
from __future__ import annotations

import re
from typing import Any

from gtm.modules.sequences.vocabulary import MERGE_FIELDS

FIELD = re.compile(r"\{\{\s*([a-zA-Z_]+)\s*\}\}")
PIECE = re.compile(r"\{\{\s*ai\s*:\s*([^{}]*?)\s*\}\}", re.IGNORECASE)
MAX_PIECES = 3
PIECE_WORDS = (5, 200)
PIECE_SYNTAX = "{{ai: instruction}}"


def pieces_in(text: str | None) -> list[tuple[str, str]]:
    """A text's AI pieces in order, as (id, instruction): p1, p2, p3."""
    return [(f"p{number}", match.group(1)) for number, match in enumerate(PIECE.finditer(text or ""), start=1)]


def piece_problems(text: str | None) -> list[str]:
    """Why a step's AI pieces can't go live as they are."""
    found = pieces_in(text)
    out = [f"A step can have {MAX_PIECES} AI pieces at most; this has {len(found)}."] if len(found) > MAX_PIECES else []
    if any(not PIECE_WORDS[0] <= len(instruction) <= PIECE_WORDS[1] for _id, instruction in found):
        out.append(f"An AI piece needs an instruction of {PIECE_WORDS[0]} to {PIECE_WORDS[1]} characters, like {{{{ai: one sentence about their recent work}}}}.")
    return out


# [Company], [pass offer], [your topic]: a gap someone meant to fill. A short bracketed phrase that starts with a letter; a link's [text](url) is not one.
BRACKET = re.compile(r"\[[A-Za-z][^\]\n]{0,60}\](?!\()")


def bracket_gaps(steps: list[Any]) -> list[str]:
    """Each step's bracketed placeholders, as 'Step 2: [Company]', for the emails and notes a person would read. AI pieces and merge fields are not placeholders."""
    out: list[str] = []
    for number, step in enumerate(steps, start=1):
        for text in (step.subject, step.body, step.notes, *((step.variant_b or {}).values() if isinstance(step.variant_b, dict) else ())):
            if isinstance(text, str):
                out += [f"Step {number}: {found}" for found in dict.fromkeys(BRACKET.findall(PIECE.sub("", FIELD.sub("", text))))]
    return list(dict.fromkeys(out))


def marked(text: str) -> str:
    """The text as the piece writer is shown it: each gap as {{piece:p1}}, so its instruction isn't read as the rep's words."""
    numbers = iter(range(1, 1000))
    return PIECE.sub(lambda _match: f"{{{{piece:p{next(numbers)}}}}}", text)


def place(text: str, texts: dict[str, str]) -> tuple[str, list[str]]:
    """Each piece's text put in its place, by the CRM, so the words around it can't change. The ids left unfilled stay as the rep wrote them."""
    numbers = iter(range(1, 1000))
    left: list[str] = []

    def fill(match: re.Match[str]) -> str:
        key = f"p{next(numbers)}"
        if value := (texts.get(key) or "").strip():
            return value
        left.append(key)
        return match.group(0)

    return PIECE.sub(fill, text), left


def fields_in(*texts: str | None) -> set[str]:
    return {match.group(1).lower() for text in texts if text for match in FIELD.finditer(text)}


def unknown_fields(*texts: str | None) -> list[str]:
    return sorted(fields_in(*texts) - set(MERGE_FIELDS))


def render(text: str | None, values: dict[str, Any]) -> tuple[str, list[str]]:
    """The text with every field filled, and the fields it couldn't fill (blank or unknown)."""
    missing: list[str] = []

    def fill(match: re.Match[str]) -> str:
        key = match.group(1).lower()
        value = str(values.get(key) or "").strip()
        if not value:
            missing.append(key)
            return match.group(0)
        return value

    return FIELD.sub(fill, text or ""), sorted(set(missing))


SIGN_OFF = "The Beacon team"


def values_for(*, first_name: str | None, last_name: str | None, title: str | None, company: str | None, sender_name: str | None) -> dict[str, str]:
    sender = (sender_name or "").strip()
    return {
        "first_name": (first_name or "").strip(),
        "last_name": (last_name or "").strip(),
        "title": (title or "").strip(),
        "company": (company or "").strip(),
        "sender_name": sender or SIGN_OFF,
        "sender_first_name": sender.split(" ")[0] if sender else SIGN_OFF,  # never a named person a prospect didn't get from the rep: "The Beacon team"
    }


def label(field: str) -> str:
    return MERGE_FIELDS.get(field, field.replace("_", " "))
