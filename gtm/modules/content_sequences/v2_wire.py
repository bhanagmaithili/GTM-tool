"""Where the v2 workflows' answers meet the CRM's own answer shape: called by agent_contract.normalise for a contract_version 1.0 answer, it hands the answer's ``result`` to every registered reader (v2_registry), each of which adds the draft, the check or the
package (or a partial status with a reason) for its own workflow, so the existing finish code (finish_draft, recheck.finish_recheck, finish_package) takes them in unchanged. Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_registry


def lift(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """``out`` (the answer with its result unwrapped) plus what each registered reader finds in ``result``. A key the answer already has is left alone by the readers."""
    out = dict(out)
    for reader in v2_registry.readers():
        out = reader(parsed, result, out)
    if sources := _claim_sources(result):
        out["claim_sources"] = sources  # the F ids the draft says it used
    return out


def _claim_sources(result: dict[str, Any]) -> list[str]:
    """The approved-fact ids (F1..Fn) a draft's claims_used name: the result's own, or its first post's."""
    posts = result.get("posts")
    used = result.get("claims_used") or ((posts[0] or {}).get("claims_used") if isinstance(posts, list) and posts and isinstance(posts[0], dict) else None) or []
    found = [str(c.get("source")).strip() for c in used if isinstance(c, dict) and c.get("source")]
    return sorted({f for f in found if f.startswith("F") and f[1:].isdigit()}, key=lambda f: int(f[1:]))
