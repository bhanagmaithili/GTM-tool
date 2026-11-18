"""What the pipeline's Checker said about a draft, kept on the piece so Review and send can show it. Display only: it never blocks an approval, a person decides.

Studio's answer carries ``check`` as {verdict, issues[...]} or, as the Checker agent really sends it, {verdict, blocking_count, summary_for_approver, checks[{id, result, flags[{issue, fix, evidence, location}]}]} (the inner names are the Checker agent's own); this reads both tolerantly. A verdict that is not pass, flag or fail is not guessed: it
is kept as sent in ``check_raw`` and the verdict stays empty. An answer with no check changes nothing; a later answer replaces the earlier one.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from gtm.modules.content import check_rows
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
    if not (rule or excerpt):
        return None
    out = {"rule": rule, "excerpt": excerpt, "severity": severity}
    for key in ("fix", "location"):
        if _text(item.get(key), 600):
            out[key] = _text(item.get(key), 600)
    return out


def _from_checks(checks: Any) -> list[dict[str, str]]:
    """The issues the Checker keeps under checks[].flags: severity is the check's own result (warn or fail); a check that passed has none to show."""
    found: list[dict[str, str]] = []
    for check in checks if isinstance(checks, list) else []:
        if not isinstance(check, dict) or not isinstance(check.get("flags"), list):
            continue
        result = _text(check.get("result"), 40).lower()
        for flag in check["flags"]:
            issue = _issue(flag)
            if issue:
                found.append({**issue, "severity": issue["severity"] or result})
    return found


def _raw(part: Any) -> dict[str, Any]:
    """The answer as sent, small: the part itself when it fits, else its text cut short. The approver summary and the blocking count are kept either way."""
    text = _text(part, 10**6)
    keep = {k: part[k] for k in ("summary_for_approver", "blocking_count") if isinstance(part, dict) and part.get(k) not in (None, "")}
    if len(text) <= RAW_LIMIT and isinstance(part, dict):
        return part
    kept = check_rows.rows(part.get("checks")) if isinstance(part, dict) else []
    return {**keep, **({"rows": kept} if kept else {}), "text": text[:RAW_LIMIT]}  # the per-check rows survive a cut answer so the panel can still show them


def short_line(found: dict[str, Any] | None) -> str:
    """One plain line for the History comment instead of the raw answer, e.g. "The Checker said fail: 2 to fix.", or "" when the answer carries no check."""
    checked = parse(found)
    if not checked:
        return ""
    to_fix = len(checked["issues"])
    said = f"The Checker said {checked['verdict']}" if checked["verdict"] else "The Checker answered without a pass, flag or fail"
    return f"{said}: {to_fix} to look at." if to_fix else f"{said}."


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
        said = "flag" if said in ("pass_with_warnings", "pass with warnings") else said  # the live Checker's word for "only warnings"
        verdict = said if said in VERDICTS else None
        raw_issues = part.get("issues") if isinstance(part.get("issues"), list) else part.get("flags") if isinstance(part.get("flags"), list) else []
        issues = [i for i in (_issue(x) for x in raw_issues[:MAX_ISSUES]) if i]
        issues = (issues + _from_checks(part.get("checks")))[:MAX_ISSUES]
    return {"verdict": verdict, "issues": issues, "raw": _raw(part)}


def body_sha(body: str | None) -> str:
    """A short fingerprint of the draft text, so the panel can say "edited since the last check" and the same text is never re-checked twice."""
    return hashlib.sha256((body or "").strip().encode()).hexdigest()[:16]


BRIEF_LIMIT = 3000


def checked_brief(raw: Any) -> Any:
    """The brief the draft was made from, when it was kept with the stamp."""
    mark = raw.get("_crm") if isinstance(raw, dict) else None
    return mark.get("brief") if isinstance(mark, dict) else None


def checked_sha(raw: Any) -> str | None:
    """The fingerprint of the text the kept check was about, when it was stamped (an older check has none and is never called stale)."""
    mark = raw.get("_crm") if isinstance(raw, dict) else None
    return mark.get("body_sha") if isinstance(mark, dict) else None


def apply(piece: Piece, checked: dict[str, Any] | None, now: datetime, *, replaced: bool = False, sha: str | None = None) -> None:
    """Keep the check on the piece; nothing changes when the answer had none, unless the body was replaced: a verdict about the old text must not stay on the new one. ``sha`` is the fingerprint of the text that was checked (default: the piece's text now)."""
    if not checked:
        if replaced:
            piece.check_verdict, piece.check_issues, piece.check_raw, piece.check_at = None, [], None, None
        return
    raw = checked["raw"]
    mark: dict[str, Any] = {"body_sha": sha or body_sha(piece.body)}
    kept_brief = checked.get("brief") or checked_brief(piece.check_raw)  # the draft's brief rides along with the stamp so a re-check can send it (the Checker's C6 only warns without one)
    if kept_brief and len(json.dumps(kept_brief, default=str)) <= BRIEF_LIMIT:
        mark["brief"] = kept_brief
    stamped = {**raw, "_crm": mark} if isinstance(raw, dict) else raw
    piece.check_verdict, piece.check_issues, piece.check_raw, piece.check_at = checked["verdict"], checked["issues"], stamped, now
