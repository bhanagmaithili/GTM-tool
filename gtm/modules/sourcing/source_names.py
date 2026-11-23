"""What a research source is called. Studio's IDs carry the motion they started in, can spell one source two ways, and some are run types rather than sources."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import case, func, or_

RE_RESEARCH, JOB_BOARDS = "reresearch", "jobboards"
IMPORTED = "accountimport"  # source_id "account_import": a list a person imported by company name and domain
_LABELS = {RE_RESEARCH: "Re-research", JOB_BOARDS: "Job boards", IMPORTED: "Imported"}
_MOTION = re.compile(r"^m\d+_")
_MOTION_SQL = "^m[0-9]+_"
# Runs that looked at an account again, not places accounts were found.
_RE_RESEARCH_STARTS = ("accountre", "rework")
_JOB_STARTS = "job"
_SPELLINGS = {"thomabravo": "thoma_bravo"}
_FAMILIES = (("pe_portfolio", "PE portfolio"), ("vc_portfolio", "VC portfolio"), ("cloud_marketplace", "Cloud marketplace"), ("g2", "G2"), ("growth", "Growth list"), ("psa", "PSA"), ("analyst", "Analyst"))
_CAPITALS = frozenset({"ap", "cpq", "ehr", "emr", "erp", "fp&a", "hcm", "hg", "kkr", "plm", "psa", "rcm", "tpg"})


def _plain(source_id: str) -> str:
    return _MOTION.sub("", source_id.strip().lower())


def source_key(source_id: str) -> str:
    """The same for every spelling of a source, and for a key that's already been worked out."""
    squashed = _plain(source_id).replace("_", "")
    if squashed.startswith(_RE_RESEARCH_STARTS):
        return RE_RESEARCH
    return JOB_BOARDS if squashed.startswith(_JOB_STARTS) else squashed


def source_key_column(a: Any) -> Any:
    """``source_key`` for the queue's filter, so it finds what the list of choices offers."""
    squashed = func.replace(func.regexp_replace(func.lower(func.trim(a.source_id)), _MOTION_SQL, ""), "_", "")
    return case(
        (or_(*(squashed.startswith(start) for start in _RE_RESEARCH_STARTS)), RE_RESEARCH),
        (squashed.startswith(_JOB_STARTS), JOB_BOARDS),
        else_=squashed,
    )


def _words(text: str) -> str:
    return " ".join(word.upper() if word in _CAPITALS else word.capitalize() for word in text.split("_"))


def source_label(source_id: str | None) -> str | None:
    """A reviewer's name for it. An ID that isn't in Studio's shape is kept as it came."""
    raw = (source_id or "").strip()
    if not raw:
        return None
    label = _LABELS.get(source_key(raw))
    if label:
        return label
    if "_" not in raw:
        return raw
    plain = _plain(raw)
    for wrong, right in _SPELLINGS.items():
        plain = plain.replace(wrong, right)
    for start, name in _FAMILIES:
        if plain == start:
            return name
        if plain.startswith(f"{start}_"):
            return f"{name}: {_words(plain[len(start) + 1:])}"
    return _words(plain)
