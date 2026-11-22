"""Read a Studio v2 workflow's answer (contract_version 1.0: {status, errors[], result{...}, usage}) into the shapes the CRM already takes in: the draft ({title, body}), the check ({verdict, checks, claims, open_questions}) and the package.
Called by agent_contract.normalise for the ``result`` of an answer; a result in the old shape (draft/title/body already there) is left alone. Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

CHECK_KEYS = ("verdict", "checks", "claims", "open_questions")


def _s(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _title(*candidates: Any, body: str = "") -> str:
    """The first non-empty candidate, else the first words of the body: a social post, answer or script is never refused for having no title."""
    for c in candidates:
        if _s(c):
            return _s(c)[:300]
    return " ".join(body.split()[:10])[:300] or "Untitled draft"


def _notes(result: dict[str, Any], extra_posts: int = 0) -> str:
    """What the rep should see beside the draft: Studio's open questions, leftover markers, a cut-off flag, and how many more variants it wrote."""
    said = [str(q) for q in result.get("open_questions") or [] if q][:5]
    if result.get("markers_left"):
        said.append("Markers such as [to confirm] are still in the text.")
    if extra_posts:
        said.append(f"{extra_posts} more variant(s) came back and were not taken.")
    return " ".join(said)


def draft_of(result: dict[str, Any]) -> dict[str, Any] | None:
    """{title, body, check} from a v2 drafter's result, or None when the result is not one."""
    if isinstance(result.get("posts"), list) and result["posts"]:  # social-drafter
        first = result["posts"][0] if isinstance(result["posts"][0], dict) else {}
        body = _s(first.get("text"))
        return {"title": _title(first.get("label"), first.get("hook"), body=body), "body": body, "check": _notes(result, len(result["posts"]) - 1)}
    if _s(result.get("body_md")) and ("subject" in result or "preheader" in result):  # email-drafter
        body = _s(result["body_md"])
        return {"title": _title(result.get("subject"), body=body), "body": body, "check": _notes(result)}
    if _s(result.get("answer_md")):  # community-answer
        body = _s(result["answer_md"])
        note = _s(result.get("disclosure_note"))
        return {"title": _title(body=body), "body": body, "check": " ".join(p for p in (note, _notes(result)) if p)}
    if isinstance(result.get("scenes"), list) and result["scenes"]:  # script-drafter
        body = "\n\n".join(_s(s.get("spoken")) for s in result["scenes"] if isinstance(s, dict) and _s(s.get("spoken")))
        return {"title": _title(result.get("title"), result.get("hook"), body=body), "body": body, "check": _notes(result)}
    return None


def _flagged(check: Any) -> Any:
    """A v2 check {id, result, detail, fix} as the CRM's check row: a warn or fail carries its detail and fix as the flag shown in the panel."""
    if not isinstance(check, dict) or "flags" in check or str(check.get("result") or "").lower() not in ("warn", "fail") or not _s(check.get("detail")):
        return check
    return {**check, "flags": [{"issue": _s(check["detail"]), "fix": _s(check.get("fix"))}]}


def lift(result: dict[str, Any]) -> dict[str, Any]:
    """The extra top-level keys for a v2 result: ``draft`` (when it carries a draft), ``check`` (a checker's verdict, checks, claims and open questions), ``truncated`` when Studio said it cut the text."""
    out: dict[str, Any] = {}
    if "draft" not in result and (found := draft_of(result)) is not None:
        out["draft"] = {k: found[k] for k in ("title", "body")}
        if found["check"] and "check" not in result:
            out["check"] = found["check"]  # the notes beside the draft (open questions, leftover markers, extra variants), where the draft's own check goes
    if "check" not in result and "verdict" in result and isinstance(result.get("checks"), list):
        out["check"] = {k: result[k] for k in CHECK_KEYS if k in result}
        out["check"]["checks"] = [_flagged(c) for c in result["checks"]]
    if result.get("truncated") is True:
        out["truncated"] = True
    return out


def package_line(package: dict[str, Any]) -> str:
    """What the rep sees of a package in the publish step's message: its target and size (message_text, copy_text or htmlContent), never a sent or posted claim."""
    text = next((package[k] for k in ("message_text", "copy_text", "htmlContent", "textContent") if isinstance(package.get(k), str)), "")
    return f"{package.get('target') or 'package'}, {len(text):,} characters ready" if text else "package ready"
