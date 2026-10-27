"""What an engagement signal says: its label, a snippet, and the likely reason.

A port of the legacy board's ``_signal_label`` and ``_infer_engagement_reason``.
"""
from __future__ import annotations

from typing import Any

_FRIENDLY_SOURCE = {
    "tldv": "tl;dv", "aircall": "Aircall", "google_calendar": "Google Calendar", "gmail": "Gmail",
    "personal_email_sync": "Gmail", "instantly": "Instantly", "manual": "manual log", "instantly_sync": "Instantly",
}  # fmt: skip

PRICING = ("pricing", "commercial", "quote", "proposal", "budget", "package")
POC = ("poc", "pilot", "proof of concept")
SECURITY = ("security", "legal", "procurement", "msa", "dpa", "infosec")
POSITIVE = ("agreed", "approved", "move forward", "confirmed", "interested", "ready")
REPLY = ("reply", "replied", "interested")


def snippet(value: str | None, limit: int = 160) -> str:
    if not value:
        return ""
    text = " ".join(str(value).split())
    return text[: limit - 1].rstrip() + "…" if len(text) > limit else text


def signal_label(row: Any) -> dict[str, Any]:
    kind, source = row.type or "activity", row.source or ""
    if kind == "email":
        sender = (row.email_from or "").strip()
        label = f"Email · {sender}" if sender else "Email"
    elif kind == "call":
        label = "Aircall · call" if source == "aircall" else "Call"
    elif kind == "meeting":
        label = "Calendar · meeting" if source == "google_calendar" else "Meeting"
    elif kind == "transcript":
        label = "tl;dv · transcript" if source == "tldv" else "Call transcript"
    elif kind == "note":
        label = "Note logged"
    else:
        label = kind.replace("_", " ").capitalize()
    detail = next((s for s in (snippet(row.ai_summary), snippet(row.content), snippet(row.email_subject)) if s), "")
    return {
        "type": kind,
        "source": source,
        "label": label,
        "source_label": _FRIENDLY_SOURCE.get(str(source).strip().lower(), ""),
        "detail": detail,
    }


def _norm(value: Any) -> str:
    return (value or "").strip().lower() if isinstance(value, str) or value is None else ""


def _metadata_text(metadata: Any) -> list[str]:
    if not isinstance(metadata, dict):
        return []
    found = [_norm(metadata.get(key)) for key in (
        "summary", "content", "text", "transcription", "thread_latest_message_text", "thread_context_excerpt",
        "google_doc_transcript", "follow_up_email_draft",
    ) if isinstance(metadata.get(key), str) and metadata[key].strip()]  # fmt: skip
    for entry in metadata.get("topics") or []:
        value = (entry.get("name") or entry.get("label") or entry.get("topic")) if isinstance(entry, dict) else entry
        if isinstance(value, str) and value.strip():
            found.append(_norm(value))
    for entry in metadata.get("action_items") or metadata.get("items") or []:
        value = (entry.get("text") or entry.get("title") or entry.get("content")) if isinstance(entry, dict) else entry
        if isinstance(value, str) and value.strip():
            found.append(_norm(value))
    ci = metadata.get("conversation_intelligence")
    if isinstance(ci, dict):
        found += [_norm(ci[key]) for key in ("summary", "transcription") if isinstance(ci.get(key), str) and ci[key].strip()]
        for bucket in ("topics", "action_items", "sentiments"):
            found += [_norm(item) for item in ci.get(bucket) or [] if isinstance(item, str) and item.strip()]
    return found


def _text(row: Any) -> str:
    parts = [_norm(row.ai_summary), _norm(row.content), _norm(row.email_subject), _norm(row.email_from),
             *_metadata_text(row.metadata)]  # fmt: skip
    return " ".join(part for part in parts if part)


def _any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def infer_reason(rows: list[Any], *, side: str) -> str | None:
    """Why the latest touches matter, from the last six on this side."""
    if not rows:
        return None
    recent = sorted(rows, key=lambda row: row.created_at, reverse=True)[:6]
    latest = recent[0]
    source, kind = (latest.source or "").strip().lower(), (latest.type or "").strip().lower()
    text = " ".join(_text(row) for row in recent)
    conversation = source in {"tldv", "aircall"} or kind in {"call", "meeting", "transcript"}
    if side == "client":
        if _any(text, POC) and _any(text, POSITIVE):
            return "Client is moving forward on POC"
        if _any(text, PRICING):
            return "Client is engaging on pricing"
        if _any(text, SECURITY):
            return "Client is discussing security or legal"
        if source == "instantly" and _any(text, REPLY):
            return "Prospect replied to outreach"
        if conversation:
            return "Client conversation captured recent next steps"
        return "Client replied on the conversation" if kind == "email" else "Client activity is recent"
    if _any(text, POC) and _any(text, POSITIVE):
        return "Rep is advancing POC next steps"
    if _any(text, PRICING):
        return "Rep is working the pricing thread"
    if _any(text, SECURITY):
        return "Rep is handling security or legal follow-up"
    if source == "instantly":
        return "Rep outreach has live buyer engagement" if _any(text, REPLY) else "Rep sequence is active"
    if conversation:
        return "Rep has fresh conversation intel"
    if kind == "email":
        return "Rep sent a recent follow-up"
    return "Rep logged a recent deal update" if kind == "note" else "Rep activity is recent"
