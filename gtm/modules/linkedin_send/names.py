"""Tolerant person-name and company comparison for LinkedIn rows (Rakesh, 12 Nov 2026). Pure functions: no database, no network.

A LinkedIn name differs from the CRM's in small ways: case, accents, a middle name or initial, a title (Dr.), a suffix (Jr, MBA), an emoji, a nickname.
Those are forgiven. The first and the last name are not: they must agree. A name alone never proves anything, so the caller also asks for the company."""
from __future__ import annotations

import re
import unicodedata

TITLES = frozenset({"dr", "prof", "professor", "mr", "mrs", "ms", "miss", "mx", "sir", "eng", "ing"})
SUFFIXES = frozenset({
    "jr", "sr", "ii", "iii", "iv", "mba", "pmp", "phd", "cpa", "md", "esq", "cfa", "cissp", "csm", "cpm", "shrm", "scp", "rn", "dds", "dvm",
    "msc", "bsc", "mph", "frm", "cma", "cfp", "ccna", "itil", "spc", "cscp", "cpim", "pmi", "acp", "pgp",
})  # fmt: skip
COMPANY_SUFFIXES = frozenset({"inc", "incorporated", "ltd", "limited", "llc", "llp", "lp", "corp", "corporation", "co", "company", "plc", "gmbh", "ag", "sa", "pvt", "pty", "bv", "nv", "oy", "ab"})

# A short, safe list: each row is one name and its short forms. Used only when the company is corroborated too.
_NICKNAME_ROWS = (
    ("robert", "bob", "rob"), ("william", "bill", "will"), ("michael", "mike"), ("james", "jim"), ("david", "dave"), ("elizabeth", "liz"), ("thomas", "tom"),
    ("matthew", "matt"), ("christopher", "chris"), ("daniel", "dan"), ("joseph", "joe"), ("anthony", "tony"), ("benjamin", "ben"), ("nicholas", "nick"), ("steven", "steve"),
)  # fmt: skip
NICKNAMES = {short: row[0] for row in _NICKNAME_ROWS for short in row}

_PARENS = re.compile(r"[(\[{][^)\]}]*[)\]}]")


def _plain(value: object) -> str:
    """Lower-case letters and digits only, one space between words: no accents, emoji, punctuation or brackets (a '(she/her)' goes with them)."""
    text = _PARENS.sub(" ", unicodedata.normalize("NFKD", str(value or "")))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold().replace("&", " and ")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def name_tokens(value: object) -> list[str]:
    """A person's name as its words: no titles up front, no suffixes or lone trailing initial at the end, no punctuation or emoji."""
    words = _plain(value).split()
    while len(words) > 1 and words[0] in TITLES:
        words.pop(0)
    while len(words) > 2 and (words[-1] in SUFFIXES or len(words[-1]) == 1):
        words.pop()
    return words


_GROUP_SPLIT = re.compile(r"\s+and\s+|\s*[&+,;/]\s*", re.I)


def looks_like_group(value: object) -> bool:
    """A group thread's title ('Dana Lee, Omar Khan' or 'Dana Lee and 2 others'): two or more parts that are each a name. A credential after a comma ('Dana Lee, PhD') is not a part."""
    raw = _PARENS.sub(" ", str(value or ""))
    parts = [part for part in _GROUP_SPLIT.split(raw) if part.strip()]
    if len(parts) < 2:
        return False
    namey = [part for part in parts if len([w for w in _plain(part).split() if w not in SUFFIXES]) >= 1 and not set(_plain(part).split()) <= SUFFIXES]
    return len(namey) >= 2 or bool(re.search(r"\band\s+\d+\s+others?\b", raw, re.I))


def normalize_person_name(value: object) -> str:
    return " ".join(name_tokens(value))


def _first_alike(a: str, b: str, allow_nicknames: bool) -> bool:
    if a == b:
        return True
    if len(a) == 1 or len(b) == 1:  # an initial stands for a first name that starts with it
        return a[0] == b[0]
    return allow_nicknames and NICKNAMES.get(a, a) == NICKNAMES.get(b, b)


def same_person_name(a: object, b: object, *, allow_nicknames: bool = False) -> bool:
    """The first and the last name agree (a lone initial may stand for a first name; middle names are ignored). Nicknames only when asked."""
    ta, tb = name_tokens(a), name_tokens(b)
    if len(ta) < 2 or len(tb) < 2 or ta[-1] != tb[-1]:
        return False
    if len(ta[-1]) == 1:
        return False
    return _first_alike(ta[0], tb[0], allow_nicknames)


def is_initial_only(a: object) -> bool:
    tokens = name_tokens(a)
    return bool(tokens) and len(tokens[0]) == 1


def normalize_company(value: object) -> str:
    """A company's name without case, accents, punctuation or a trailing Inc / Ltd / LLC / Corp."""
    words = _plain(value).split()
    while len(words) > 1 and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def company_corroborated(account_name: object, headline: object) -> bool:
    """The account's name appears in the headline as a whole-word phrase ('VP Services at Acme Payroll, Inc.' has 'Acme Payroll')."""
    company = normalize_company(account_name)
    if len(company) < 2:
        return False
    return f" {company} " in f" {_plain(headline)} "


def company_of_headline(headline: object) -> str | None:
    """The company a headline names after ' at ' or '@' ('VP Services at Acme Payroll' gives 'Acme Payroll'), else None."""
    text = str(headline or "").strip()
    match = re.search(r"(?:\s+at\s+|\s*@\s*)(.+)$", text, flags=re.IGNORECASE)
    company = match.group(1).strip() if match else ""
    return company or None
