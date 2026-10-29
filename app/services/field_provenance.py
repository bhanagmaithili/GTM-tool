"""Which account fields research leaves alone.

The rebuilt CRM records where each edited field's value came from in
``companies.enrichment_sources["_provenance"]``: "manual" when someone typed it,
"linkedin" when the Chrome extension brought it in from the company's LinkedIn
page. Research and enrichment don't overwrite those; they still fill every field
nobody has set.
"""
from __future__ import annotations

from typing import Any

PROVENANCE_KEY = "_provenance"
KEPT_SOURCES = frozenset({"manual", "linkedin"})


def kept(company: Any, field: str) -> bool:
    """True when a person set this field (by hand, or from LinkedIn), so research shouldn't replace it."""
    sources = getattr(company, "enrichment_sources", None)
    marks = sources.get(PROVENANCE_KEY) if isinstance(sources, dict) else None
    mark = marks.get(field) if isinstance(marks, dict) else None
    return isinstance(mark, dict) and mark.get("source") in KEPT_SOURCES
