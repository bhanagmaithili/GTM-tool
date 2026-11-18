"""Which item a marketing task is about: (source_kind, source_id), from the columns when a creator set them, else from the system_key prefix (the same rule migration 810 backfills with)."""
from __future__ import annotations

from typing import Any

PREFIXES = (("event_item:", "event_item"), ("event_logistics:", "event_logistics"), ("content_run:", "content_step"), ("content_measure:", "measure"), ("backlog_todo:", "backlog_todo"))
STEP_KINDS_ON_THE_PIECE = ("review", "approve", "publish")  # the piece is the row for these steps, not the task
EVENT_KINDS = ("event_item", "event_logistics", "event_task")


def source_of(row: Any) -> tuple[str, str]:
    """Never empty: a task about nothing in particular is its own item ("task", its id)."""
    kind, ident = getattr(row, "source_kind", None), getattr(row, "source_id", None)
    if kind and ident:
        return kind, ident
    key = row.system_key or ""
    for prefix, kind in PREFIXES:
        if key.startswith(prefix):
            return kind, key[len(prefix):]
    if key.startswith("content_staged:"):
        return "staged_page", key.split(":")[1]
    payload = row.action_payload or {}
    if row.source == "audit_finding" and payload.get("finding_id"):
        return "audit_finding", str(payload["finding_id"])
    if row.source == "marketing_signal" and key:
        return "lead", key
    if row.entity_type == "event":
        return "event_task", str(row.id)
    return "task", str(row.id)


def tag_of(kind: str) -> str:
    if kind in EVENT_KINDS:
        return "london_event"
    return {"audit_finding": "audit_finding", "measure": "measure", "lead": "lead", "review_piece": "review", "staged_page": "review", "backlog_todo": "planning"}.get(kind, "task")
