"""Where Hand B's pure readers (v2_results) meet the CRM's own answer shape: called by agent_contract.normalise for a contract_version 1.0 answer, it adds the draft ({title, body}), the check (verdict, checks with their flags, claims, open
questions) and, for a blocked package, a partial status with the reason in errors[], so the existing finish code (finish_draft, recheck.finish_recheck, finish_package) takes them in unchanged. Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_results


def _title(title: str, body: str) -> str:
    """A social post has no title block: the label, else the hook (v2_results), else its first words, so the piece is never refused for a missing title."""
    return title or " ".join(body.split()[:10])[:300] or "Untitled draft"


def _flagged(check: Any) -> Any:
    """A v2 check {id, result, detail, fix} as the CRM's check row: a warn or fail carries its detail and fix as the flag the panel shows."""
    detail = check.get("detail") if isinstance(check, dict) else None
    if not isinstance(check, dict) or "flags" in check or str(check.get("result") or "").lower() not in ("warn", "fail") or not isinstance(detail, str) or not detail.strip():
        return check
    return {**check, "flags": [{"issue": detail.strip(), "fix": str(check.get("fix") or "").strip()}]}


def _claim_row(claims: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One check row for the claims the approved facts do not support, so the panel names each claim's text, where it came from and what to do about it (a claim that IS supported needs no row)."""
    flags = [{"issue": "Not supported by an approved fact" + (f" (source: {c['source']})" if c.get("source") else ""), "evidence": str(c.get("claim") or "").strip(), "location": "", "fix": "Add an approved fact that supports it, or remove the claim from the text."}
             for c in claims if isinstance(c, dict) and c.get("supported") is False and str(c.get("claim") or "").strip()]
    return {"id": "claims", "name": "Claims", "result": "warn", "flags": flags} if flags else None


def lift(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """``out`` (the answer with its result unwrapped) plus what the v2 readers find in ``result``. A key the answer already has is left alone."""
    out = dict(out)
    if "draft" not in result and (draft := v2_results.draft_from(result)) is not None:
        out["draft"] = {"title": _title(draft.title, draft.body), "body": draft.body}
        if draft.history and "brief" not in out:
            out["brief"] = draft.history  # the drafter's notes (extra variants, hashtags, claims used, open questions, leftover markers) go to the run's notes text, NEVER stored as a check: a check without a verdict would stamp the piece as already checked
        if draft.truncated:
            out["truncated"] = True
    if "check" not in out and (check := v2_results.check_from(result)) is not None:
        rows = [_flagged(c) for c in check.checks] + ([row] if (row := _claim_row(check.claims)) else [])
        out["check"] = {"verdict": check.verdict, "checks": rows, "claims": check.claims, "open_questions": check.open_questions, "summary": check.summary}
    errors = [str(e) for e in parsed.get("errors") or []]
    if "package" in result or result.get("blocked") or any("package:" in e for e in errors):  # a packager's answer (a draft's partial status is not one)
        packed = v2_results.package_from(result, parsed.get("status"), errors)
        if packed.package:
            out["package"] = packed.package
        elif packed.blocked:  # no package: the run is partial with the reason, never stored as a package
            out.pop("package", None)
            out["status"], out["errors"] = "partial", [*errors, f"package: blocked: {packed.blocked}"]
    return out
