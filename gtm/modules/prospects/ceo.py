"""Who counts as a CEO (Rakesh, 4 Nov): they have their own view under Prospects, and nothing adds them to a campaign by itself.

A title naming the CEO or Chief Executive, "Founder & CEO" included. Not a plain Founder, President or MD, and not someone who
works for the CEO ("EA to the CEO", "Office of the CEO") or a deputy. This is the only place that decides it, so widening it is
one change here: the Python check and the SQL filter are built from the same words.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import and_, func, not_

_CEO = r"{b}(ceo|chief executive){b}"
_NOT_CEO = r"({b}(to|of|for|deputy|vice|assistant|associate|ea|pa){b}\W*(the\W+)?(ceo|chief executive){b})|{b}(deputy|vice|assistant)\W+chief executive{b}"

_ceo = re.compile(_CEO.format(b=r"\b"), re.IGNORECASE)
_not_ceo = re.compile(_NOT_CEO.format(b=r"\b"), re.IGNORECASE)
# Postgres regular expressions spell a word boundary \y.
_SQL_CEO, _SQL_NOT_CEO = _CEO.format(b=r"\y"), _NOT_CEO.format(b=r"\y")

NOT_BY_ITSELF = "A CEO: a campaign doesn't start on them by itself."


def is_ceo(title: str | None) -> bool:
    text = title or ""
    return bool(_ceo.search(text)) and not _not_ceo.search(text)


def is_ceo_sql(title: Any) -> Any:
    """The same test as a filter on a title column."""
    text = func.coalesce(title, "")
    return and_(text.op("~*")(_SQL_CEO), not_(text.op("~*")(_SQL_NOT_CEO)))
