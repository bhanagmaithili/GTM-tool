"""Telling account names apart the way a pasted list means them: case, spaces, marks and company endings don't matter (Rakesh, 10 Nov)."""
from __future__ import annotations

import re

from sqlalchemy import func, or_

from gtm.modules.accounts.models import AccountRecord as A

MAX_TERMS = 50
_SEPARATORS = re.compile(r"[,;\n\r]+")
# Endings a company name can carry or lack: "Workforce Software, LLC" is "Workforce Software".
_ENDINGS = ("incorporated", "corporation", "company", "limited", "technologies", "inc", "llc", "corp", "ltd", "plc", "gmbh", "co")


def terms_of(q: str) -> list[str]:
    """Several accounts at once (Rakesh, 5 Nov): "LabVantage, Coupa; Docebo" is three searches. A comma, semicolon or new line
    separates them; spaces inside one stay (a name is a name). Duplicates count once."""
    found = [" ".join(part.split()) for part in _SEPARATORS.split(q)]
    return list(dict.fromkeys(term for term in found if term))[:MAX_TERMS]


def squash(text: str) -> str:
    """Lower case with every space and mark taken out: "Work Force-Software" and "workforcesoftware" are the same."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def name_forms(term: str) -> list[str]:
    """Every squashed spelling of an account name that an exact entry means: with or without a company ending."""
    base = squash(term)
    for ending in _ENDINGS:
        if base.endswith(ending) and len(base) > len(ending) + 1:
            base = base[: -len(ending)]
            break
    return [base, *[base + ending for ending in _ENDINGS]]


def squashed(column):
    return func.regexp_replace(func.lower(func.coalesce(column, "")), r"[^a-z0-9]", "", "g")


def account_named(term: str):
    """Accounts whose name is this one (case, spaces and company endings ignored), or whose domain it is."""
    lowered = term.strip().lower()
    clause = squashed(A.name).in_(name_forms(term))
    if "." in lowered and " " not in lowered and "@" not in lowered:
        clause = or_(clause, func.lower(func.coalesce(A.domain, "")) == lowered)
    return clause
