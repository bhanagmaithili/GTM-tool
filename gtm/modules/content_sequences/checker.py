"""What the pipeline's Checker said about a draft, kept on the piece so Review and send can show it. Display only: it never blocks an approval, a person decides.

Studio's answer carries ``check`` as {verdict, issues[...]} (the inner names are the Checker agent's own); this reads it tolerantly. A verdict that is not pass, flag or fail is not guessed: it
is kept as sent in ``check_raw`` and the verdict stays empty. An answer with no check changes nothing; a later answer replaces the earlier one.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from gtm.modules.content.models import ContentPieceRecord as Piece

VERDICTS = ("pass", "flag", "fail")
MAX_ISSUES = 50
RAW_LIMIT = 4000


def _text(value: Any, limit: int) -> str:
    if value is None:
        return ""
    return (value if isinstance(value, str) else json.dumps(value, default=str)).strip()[:limit]


def _issue(item: Any) -> dict[str, str] | None:
    if isinstance(item, str):
        return {"rule": _text(item, 300), "excerpt": "", "severity": ""} if item.strip() else None
    if not isinstance(item, dict):
        return None
    rule = _text(item.get("rule") or item.get("code") or item.get("issue") or item.get("type") or item.get("message"), 300)
    excerpt = _text(item.get("excerpt") or item.get("quote") or item.get("text") or item.get("evidence"), 600)
    severity = _text(item.get("severity") or item.get("level"), 40)
    return {"rule": rule, "excerpt": excerpt, "severity": severity} if (rule or excerpt) else None


def _raw(part: Any) -> dict[str, Any]:
    """The answer as sent, small: the part itself when it fits, else its text cut short."""
    text = _text(part, 10**6)
    if len(text) <= RAW_LIMIT and isinstance(part, dict):
        return part
    return {"text": text[:RAW_LIMIT]}


def parse(found: dict[str, Any] | None) -> dict[str, Any] | None:
    """{verdict, issues, raw} from a pipeline answer, or None when it carries no check."""
    part = (found or {}).get("check")
    if part in (None, "", [], {}):
        return None
    if isinstance(part, str):
        try:
            decoded = json.loads(part)
            part = decoded if isinstance(decoded, dict) else part
        except ValueError:
            pass
    verdict = None
    issues: list[dict[str, str]] = []
    if isinstance(part, dict):
        said = str(part.get("verdict") or "").strip().lower()
        verdict = said if said in VERDICTS else None
        raw_issues = part.get("issues") if isinstance(part.get("issues"), list) else part.get("flags") if isinstance(part.get("flags"), list) else []
        issues = [i for i in (_issue(x) for x in raw_issues[:MAX_ISSUES]) if i]
    return {"verdict": verdict, "issues": issues, "raw": _raw(part)}


def apply(piece: Piece, checked: dict[str, Any] | None, now: datetime, *, replaced: bool = False) -> None:
    """Keep the check on the piece; nothing changes when the answer had none, unless the body was replaced: a verdict about the old text must not stay on the new one."""
    if not checked:
        if replaced:
            piece.check_verdict, piece.check_issues, piece.check_raw, piece.check_at = None, [], None, None
        return
    piece.check_verdict, piece.check_issues, piece.check_raw, piece.check_at = checked["verdict"], checked["issues"], checked["raw"], now
