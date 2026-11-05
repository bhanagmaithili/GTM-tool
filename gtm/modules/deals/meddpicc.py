"""MEDDPICC levels, evidence, score and the flag matrix.

A port of ``app/models/deal.py`` (levels, score) and ``app/services/deal_flags.py``
(flags, forecast category); parity tests hold them to the legacy results.

- A level is 0-3 (Not Started, Identified, Validated, Confirmed).
- Only dimensions with written evidence count towards the score, out of 24.
- GREEN = Confirmed with fresh evidence; YELLOW = levels 1-2, or a Confirmed
  whose evidence is missing or older than 30 days; RED = not started.
- Forecast: commit when all eight are green, pipeline when any is red,
  best case otherwise.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from gtm.modules.deals.vocabulary import MEDDPICC_FIELDS
from gtm.platform.types import utc_now_naive

MAX_LEVEL = 3
GREEN_FRESHNESS_DAYS = 30
LABELS = {
    "metrics": "Metrics", "economic_buyer": "Economic Buyer", "decision_criteria": "Decision Criteria",
    "decision_process": "Decision Process", "paper_process": "Paper Process", "identify_pain": "Identified Pain",
    "champion": "Champion", "competition": "Competition",
}  # fmt: skip


def as_object(qualification: Any) -> dict[str, Any]:
    """A deal's qualification as one object. An array (left by the MEDDPICC read's writer on a JSON-null qualification, until
    5 Nov) is its objects merged in order, the last winning; anything else is empty. Every reader goes through this."""
    if isinstance(qualification, dict):
        return qualification
    merged: dict[str, Any] = {}
    for part in qualification if isinstance(qualification, list) else []:
        if isinstance(part, dict):
            merged.update(part)
    return merged


def level(value: Any) -> int:
    """A stored level as 0-3, whatever shape it was saved in; anything unreadable is 0."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    else:
        return 0
    return max(0, min(MAX_LEVEL, number))


def levels(qualification: Any) -> dict[str, int]:
    data = as_object(qualification)
    stored = data.get("meddpicc") if isinstance(data.get("meddpicc"), dict) else {}
    return {name: level(stored.get(name)) for name in MEDDPICC_FIELDS}


def details(qualification: Any) -> dict[str, dict[str, Any]]:
    data = as_object(qualification)
    stored = data.get("meddpicc_details")
    if not isinstance(stored, dict):
        return {}
    return {key: dict(value) for key, value in stored.items() if key in MEDDPICC_FIELDS and isinstance(value, dict)}


def has_evidence(detail: dict[str, Any] | None) -> bool:
    """Written evidence: a summary, rep notes, a named contact, or tags/entities."""
    if not isinstance(detail, dict):
        return False
    for key in ("summary", "notes"):
        if isinstance(detail.get(key), str) and detail[key].strip():
            return True
    contact = detail.get("contact")
    if isinstance(contact, dict) and any(isinstance(contact.get(k), str) and contact[k].strip() for k in ("name", "email")):
        return True
    return any(
        isinstance(detail.get(key), list) and any(isinstance(item, str) and item.strip() for item in detail[key])
        for key in ("tags", "entities")
    )


def evidence_updated_at(detail: dict[str, Any] | None) -> datetime | None:
    raw = detail.get("updated_at") if isinstance(detail, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def score(qualification: Any) -> int | None:
    """0-100 from evidenced levels only; None when nothing is evidenced."""
    qualification = as_object(qualification)
    if not isinstance(qualification.get("meddpicc"), dict):
        return None
    current, notes = levels(qualification), details(qualification)
    counted = [current[name] for name in MEDDPICC_FIELDS if current[name] > 0 and has_evidence(notes.get(name))]
    return round(sum(counted) / 24 * 100) if counted else None


def flag(current: int, detail: dict[str, Any] | None, now: datetime) -> str:
    if current <= 0:
        return "red"
    if current >= MAX_LEVEL:
        if not has_evidence(detail):
            return "yellow"
        updated = evidence_updated_at(detail)
        if updated is not None and (now - updated).days > GREEN_FRESHNESS_DAYS:
            return "yellow"
        return "green"
    return "yellow"


def flag_matrix(qualification: Any, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or utc_now_naive()
    current, notes = levels(qualification), details(qualification)
    flags = {name: flag(current[name], notes.get(name), now) for name in MEDDPICC_FIELDS}
    reds = [LABELS[name] for name in MEDDPICC_FIELDS if flags[name] == "red"]
    yellows = [LABELS[name] for name in MEDDPICC_FIELDS if flags[name] == "yellow"]
    greens = sum(1 for value in flags.values() if value == "green")
    if reds:
        forecast = "pipeline"
    elif not yellows and greens == len(MEDDPICC_FIELDS):
        forecast = "commit"
    else:
        forecast = "best_case"
    return {"flags": flags, "forecast_category": forecast, "green": greens, "yellow": len(yellows), "red": len(reds),
            "blockers": reds, "yellows": yellows}  # fmt: skip
