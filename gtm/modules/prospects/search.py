"""Search over the prospect list: name, email, phone, title and company, with a relevance rank."""
from __future__ import annotations

import re

from sqlalchemy import and_, case, false, func, or_

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.prospects.models import ProspectRecord as P


MAX_TERMS = 50
_SEPARATORS = re.compile(r"[,;\n\r]+")


def terms_of(q: str) -> list[str]:
    """Several accounts at once (Rakesh, 5 Nov): "LabVantage, Coupa; Docebo" is three searches. A comma, semicolon or new line
    separates them; spaces inside one stay (a name is a name). Duplicates count once."""
    found = [" ".join(part.split()) for part in _SEPARATORS.split(q)]
    return list(dict.fromkeys(term for term in found if term))[:MAX_TERMS]


# Endings a company name can carry or lack: "Workforce Software, LLC" is "Workforce Software".
_ENDINGS = ("incorporated", "corporation", "company", "limited", "technologies", "inc", "llc", "corp", "ltd", "plc", "gmbh", "co")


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


def _squashed(column):
    return func.regexp_replace(func.lower(func.coalesce(column, "")), r"[^a-z0-9]", "", "g")


def account_named(term: str):
    """Accounts whose name is this one (case, spaces and company endings ignored), or whose domain it is."""
    lowered = term.strip().lower()
    clause = _squashed(A.name).in_(name_forms(term))
    if "." in lowered and " " not in lowered and "@" not in lowered:
        clause = or_(clause, func.lower(func.coalesce(A.domain, "")) == lowered)
    return clause


def exact_one(term: str):
    """An entry in a pasted list, taken exactly: an account's name or domain, a person's full name, or an email address. Never words inside a title."""
    squashed = squash(term)
    if not squashed:
        return false(), 9
    first, last = func.coalesce(P.first_name, ""), func.coalesce(P.last_name, "")
    person = or_(_squashed(func.concat(first, last)) == squashed, _squashed(func.concat(last, first)) == squashed)
    lowered = term.strip().lower()
    email = func.lower(func.coalesce(P.email, "")) == lowered if "@" in lowered else false()
    named = account_named(term)
    return or_(named, person, email), case((person, 0), (email, 1), (named, 6), else_=9)


def search(q: str, exact: bool = False):
    """What matches, and how well. Each term matches as one search does; the result is the union, ranked by its best match.
    Exact is only asked for by a list of two or more (the page drops it for one name); it is taken at its word if it comes with one."""
    terms = terms_of(q) or [q]
    if len(terms) == 1:
        return exact_one(terms[0]) if exact else _one(terms[0])
    parts = [exact_one(term) if exact else _one(term) for term in terms]
    return or_(*[matches for matches, _ in parts]), func.least(*[rank for _, rank in parts])


def _one(q: str):
    """One term: what matches, and how well."""
    lowered = " ".join(q.lower().split())
    escaped = lowered.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    digits = re.sub(r"\D+", "", q)
    tokens = [t for t in re.findall(r"[a-z0-9@.+'-]+", lowered) if t]
    first, last = func.lower(func.coalesce(P.first_name, "")), func.lower(func.coalesce(P.last_name, ""))
    email, title = func.lower(func.coalesce(P.email, "")), func.lower(func.coalesce(P.title, ""))
    company = func.lower(func.coalesce(A.name, ""))
    full = func.lower(func.trim(func.concat(func.coalesce(P.first_name, ""), " ", func.coalesce(P.last_name, ""))))
    reverse = func.lower(func.trim(func.concat(func.coalesce(P.last_name, ""), " ", func.coalesce(P.first_name, ""))))
    phone = func.regexp_replace(func.coalesce(P.phone, ""), r"[^0-9]", "", "g")
    blob = func.concat_ws(" ", first, last, email, func.lower(func.coalesce(P.phone, "")), title, company)

    exact_name = or_(full == lowered, reverse == lowered)
    email_exact = email == lowered if "@" in lowered else false()
    email_prefix = email.like(f"{escaped}%", escape="\\")
    phone_match = phone.like(f"%{digits}%") if len(digits) >= 4 else false()
    first_last = (
        and_(first.like(f"{tokens[0]}%"), last.like(f"{tokens[-1]}%")) if len(tokens) >= 2 else false()
    )
    every_token = and_(*[blob.like(f"%{t}%") for t in tokens]) if tokens else false()
    # A term that looks like a domain also finds the people at that account (Rakesh, 5 Nov), whoever's email it is.
    domain = func.lower(func.coalesce(A.domain, ""))
    at_domain = domain == lowered if "." in lowered and " " not in lowered and "@" not in lowered else false()
    matches = or_(exact_name, email_exact, phone_match, first_last, email_prefix, every_token, at_domain)
    rank = case(
        (exact_name, 0),
        (email_exact, 1),
        (phone == digits if len(digits) >= 4 else false(), 2),
        (first_last, 3),
        (full.like(f"{escaped}%", escape="\\"), 4),
        (email_prefix, 5),
        (company.like(f"{escaped}%", escape="\\"), 6),
        else_=9,
    )
    return matches, rank
