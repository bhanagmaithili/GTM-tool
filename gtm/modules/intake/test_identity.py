"""Who a test lead is, for qualifying and filing it (16 Nov 2026).

Every internal test lead writes from the same address domain (beacon.li), so judging or filing it by that domain made them all one company: one lead's verdict and
company landed on the others, and beacon.li (us) read as Non-target. A test lead is judged on the company typed on it instead: its web address is the one typed, else
a stand-in made from the company name (``zztestcontentco.example``), so two test leads with different companies are two companies and never share an answer.
"""
from __future__ import annotations

import re

from gtm.platform.domains import is_ours

STAND_IN_SUFFIX = ".example"


def is_own_domain(domain: str | None) -> bool:
    return bool(domain) and is_ours(f"x@{domain}")


def stand_in(company: str | None) -> str | None:
    """A web address for a test lead that typed no website: the company's name, so each company is its own. None when no company was typed."""
    slug = re.sub(r"[^a-z0-9]+", "", (company or "").lower())[:60]
    return f"{slug}{STAND_IN_SUFFIX}" if slug else None


_MARKED = re.compile(r"^marketing\+zztest-[a-z0-9._-]+@beacon\.li$")


def is_marked_test(email: str | None, domain: str | None) -> bool:
    """The one narrow test-verdict path: exactly marketing+zztest-*@beacon.li with a company domain ending .example. Nothing else counts (not +zztest on another
    domain, not a .example address without the mark), so a real lead is never taken for a test. It only settles the verdict: a test lead still never sends."""
    return bool(email and domain and _MARKED.match(email.strip().lower()) and domain.strip().lower().endswith(".example"))
