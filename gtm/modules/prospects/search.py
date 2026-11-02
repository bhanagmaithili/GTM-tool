"""Search over the prospect list: name, email, phone, title and company, with a relevance rank."""
from __future__ import annotations

import re

from sqlalchemy import and_, case, false, func, or_

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.prospects.models import ProspectRecord as P


def search(q: str):
    """What matches, and how well."""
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
    matches = or_(exact_name, email_exact, phone_match, first_last, email_prefix, every_token)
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
