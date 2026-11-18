"""The Checker's answer as one row per check, for Review and send's plain-words panel. Display only: it reads what the pipeline's Checker sent (``checks[{id, name, result, flags[{issue, fix, evidence, location}]}]``, the inner names are the Checker agent's own) and never decides anything."""
from __future__ import annotations

from typing import Any

from gtm.modules.content import check_catalog

MAX_ROWS = 40
MAX_FLAGS = 20
LIMIT = 600


def _t(value: Any, limit: int = LIMIT) -> str:
    return "" if value is None else str(value).strip()[:limit]


def rows(checks: Any) -> list[dict[str, Any]]:
    """[{id, name, meaning, result, flags[{issue, fix, evidence, location}]}], name from the catalog when the Checker sent none, meaning only when the name is the catalog's, tolerant of missing names and a bare string flag; result is pass, warn or fail as sent (lower case), else empty."""
    found: list[dict[str, Any]] = []
    for check in (checks if isinstance(checks, list) else [])[:MAX_ROWS]:
        if not isinstance(check, dict):
            continue
        flags = []
        for flag in (check.get("flags") if isinstance(check.get("flags"), list) else [])[:MAX_FLAGS]:
            item = flag if isinstance(flag, dict) else {"issue": flag} if isinstance(flag, str) else {}
            row = {k: _t(item.get(k)) for k in ("issue", "fix", "evidence", "location")}
            if row["issue"] or row["evidence"]:
                flags.append(row)
        result = _t(check.get("result") or check.get("status"), 20).lower()
        check_id = _t(check.get("id") or check.get("check_id"), 40)
        sent = _t(check.get("name") or check.get("title") or check.get("label"), 120)
        found.append({"id": check_id, "name": sent or check_catalog.name_of(check_id), "meaning": check_catalog.meaning_of(check_id, sent), "result": result if result in ("pass", "warn", "fail") else "", "flags": flags})
    return found


def rows_of(raw: Any) -> list[dict[str, Any]]:
    """The rows kept with a piece's ``check_raw``: the ones stored when the answer was cut short, else read from the answer itself."""
    if not isinstance(raw, dict):
        return []
    return rows(raw["rows"]) if isinstance(raw.get("rows"), list) else rows(raw.get("checks"))
