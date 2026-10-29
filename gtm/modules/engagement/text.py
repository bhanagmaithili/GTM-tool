"""What a touch said (a snippet) and what the latest touches are about, when they say: a POC, pricing, security or legal."""
from __future__ import annotations

import re
from typing import Any

POC = ("poc", "pilot", "proof of concept")
POSITIVE = ("agreed", "approved", "move forward", "confirmed", "interested", "ready")
PRICING = ("pricing", "commercial", "quote", "proposal", "budget", "package")
SECURITY = ("security", "legal", "procurement", "msa", "dpa", "infosec")


def snippet(value: str | None, limit: int = 160) -> str:
    if not value:
        return ""
    text = " ".join(str(value).split())
    return text[: limit - 1].rstrip() + "…" if len(text) > limit else text


def _norm(value: Any) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _metadata_text(metadata: Any) -> list[str]:
    if not isinstance(metadata, dict):
        return []
    found = [_norm(metadata.get(key)) for key in (
        "summary", "content", "text", "transcription", "thread_latest_message_text", "thread_context_excerpt",
        "google_doc_transcript", "follow_up_email_draft",
    )]  # fmt: skip
    for entry in metadata.get("topics") or []:
        found.append(_norm((entry.get("name") or entry.get("label") or entry.get("topic")) if isinstance(entry, dict) else entry))
    for entry in metadata.get("action_items") or metadata.get("items") or []:
        found.append(_norm((entry.get("text") or entry.get("title") or entry.get("content")) if isinstance(entry, dict) else entry))
    ci = metadata.get("conversation_intelligence")
    if isinstance(ci, dict):
        found += [_norm(ci.get(key)) for key in ("summary", "transcription")]
        for bucket in ("topics", "action_items", "sentiments"):
            found += [_norm(item) for item in ci.get(bucket) or []]
    return [part for part in found if part]


def _text(row: Any) -> str:
    parts = [_norm(row.ai_summary), _norm(row.content), _norm(row.email_subject), *_metadata_text(row.metadata)]
    return " ".join(part for part in parts if part)


def _any(text: str, terms: tuple[str, ...]) -> bool:
    """Whole words, plurals too: "pilots" is a pilot, "autopilot" and "pocket" aren't."""
    return bool(re.search(r"\b(?:" + "|".join(re.escape(term) for term in terms) + r")s?\b", text))


def topic(rows: list[Any]) -> str | None:
    """What the latest six touches are about, when they say."""
    if not rows:
        return None
    text = " ".join(_text(row) for row in sorted(rows, key=lambda row: row.created_at, reverse=True)[:6])
    if _any(text, POC):
        return "POC moving forward" if _any(text, POSITIVE) else "POC"
    if _any(text, PRICING):
        return "Pricing"
    return "Security or legal" if _any(text, SECURITY) else None
