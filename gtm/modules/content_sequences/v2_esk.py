"""The Employee share kit's three v2 workflows, registered with v2_registry: social-drafter (draft), checker-short-formats (re-check) and internal-chat-packager (package). Their inputs (built from what the CRM knows, only the keys each one lists) and their
answer reader (Hand B's pure readers in v2_results, put into the CRM's own answer shape: the draft, the check with its flags and unsupported claims, a blocked package as a partial run with its reason). Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_registry, v2_results
from gtm.modules.content_sequences.v2_common import ANSWER_ALLOW_LINKS, ANSWER_CHECK_LIMITS, LIMITS, is_answer, SPACE_MISSING, Refused, Source, _brief, _max_chars, _cta, _facts, _head, _piece, _signed, _text, _voice
from gtm.modules.content_sequences.v2_specs import BRIEF, SIGNED, Spec

_DRAFT_KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "voice", "limits", "approved_facts", "client_permissions", "voice_style")
SOCIAL = Spec("social-drafter", "social", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS)
CHECKER = Spec("checker-short-formats", None, ("format", "channel", "piece.body_md", "approved_facts", *BRIEF), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "brief", "limits", "approved_facts", "allow_links"))
CHAT = Spec("internal-chat-packager", "social", ("format", "channel", "piece.title", "piece.body_md", "space.name", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "space", "approver", "approved_at", "cta", "utm_rules"))


def build_social(src: Source, room: int) -> dict[str, Any]:
    out = {**_head(SOCIAL, src), "brief": _brief(src), "limits": {**LIMITS["social"], "max_chars": _max_chars(src, LIMITS["social"]["max_chars"])}, "approved_facts": _facts(src, room), "client_permissions": src.old.get("client_permissions") or [], "voice_style": src.old.get("voice_style") or "beacon"}
    if voice := _voice(src):
        out["voice"] = voice
    return out


def build_checker(src: Source, room: int) -> dict[str, Any]:
    head = _head(CHECKER, src)
    # the same cap the drafter was held to (social 1300): without it the check defaults to 3000 and an over-long post passes
    out = {**head, "piece": {k: v for k, v in _piece(src).items() if v}, "brief": _brief(src), "approved_facts": _facts(src, room), "limits": {k: (_max_chars(src, v) if k == "max_chars" else v) for k, v in (ANSWER_CHECK_LIMITS if is_answer(src) else LIMITS[head["format"]]).items() if k != "variants"}}
    return {**out, "allow_links": ANSWER_ALLOW_LINKS} if is_answer(src) else out  # an AI answer links to Beacon's own pages: the community check refuses links unless told they are allowed


def build_chat(src: Source, room: int) -> dict[str, Any]:
    space = _text(src.settings.get("share_space"))
    if not space:
        raise Refused(SPACE_MISSING)  # NO default space: a person types it on the channel
    out = {**_head(CHAT, src), "piece": _piece(src), **_signed(src), "space": {"name": space}}
    if cta := _cta(src):
        out["cta"] = cta
    return out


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


def read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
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


v2_registry.register("social-drafter", build_social, read, SOCIAL)
v2_registry.register("checker-short-formats", build_checker, read, CHECKER)
v2_registry.register("internal-chat-packager", build_chat, read, CHAT)
