"""The other channels' v2 workflows plugged into the registry (v2_registry) in one place: LinkedIn packager (v2_linkedin), community answer drafter and its short checker (v2_community), script drafter (v2_script), email drafter and Brevo packager (v2_email), longform (v2_longform), framer packager (v2_framer). Each hand's module builds its own input and reads
its own answer; this file only registers them and puts what each reader finds into the CRM's own answer shape (draft, notes, a partial status with its reasons). A reader acts only on its own workflow's result, so every registered reader can see every v2 answer.
Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from contextvars import ContextVar

from gtm.modules.content_sequences import v2_ai_answer, v2_checker, v2_community, v2_email, v2_framer, v2_linkedin, v2_longform, v2_registry, v2_script
from gtm.modules.content_sequences.v2_common import LIMITS, Source, _head, _piece, _signed, _cta, _text, _brief, _facts
from gtm.modules.content_sequences.v2_specs import SPECS, Spec


def _partial(out: dict[str, Any], parsed: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
    """Not ready to take in: the run is partial with the reasons in errors[], and nothing is stored as a draft or a package."""
    for key in ("draft", "package"):
        out.pop(key, None)
    return {**out, "status": "partial", "errors": [*[str(e) for e in parsed.get("errors") or []], *reasons]}


def _workflow(parsed: dict[str, Any]) -> str:
    return str(parsed.get("workflow") or "").lower()


# ---- LinkedIn packager (company page + founder posts)
def _linkedin_build(src: Source, room: int) -> dict[str, Any]:
    return v2_linkedin.build(src)


def _linkedin_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if "linkedin" not in _workflow(parsed) and (result.get("package") or {}).get("target") != "linkedin":
        return out
    packed = v2_linkedin.read({"status": parsed.get("status"), "errors": parsed.get("errors") or [], "result": result})  # no ``sent`` here: the compare-with-input checks need the sent payload (not kept on the run yet)
    if packed.package:
        return {**out, "package": packed.package}
    return _partial(out, parsed, [f"package: blocked: {packed.blocked}"] if packed.blocked else [])


# ---- Community answer drafter (+ its checker contract for format community)
def _community_build(src: Source, room: int) -> dict[str, Any]:
    return v2_community.build(src)


def _community_check_build(src: Source, room: int) -> dict[str, Any]:
    return v2_community.build_check(src, str((src.old.get("piece") or {}).get("body") or (src.old.get("piece") or {}).get("body_md") or ""))


def _community_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if "answer_md" not in result or _workflow(parsed).replace("-", " ").replace("_", " ").find("ai answer") >= 0:  # the AI answers drafter has its own reader
        return out
    read = v2_community.read(result, None)
    if read is None or read.problems:
        return _partial(out, parsed, list(read.problems) if read else ["Studio sent back no community answer."])
    return {**out, "draft": {"title": read.title, "body": read.body}, **({"brief": read.history} if read.history else {}), **({"truncated": True} if read.truncated else {})}  # the disclosure note is in the history the person who posts by hand reads


# ---- Script drafter (YouTube, Prebuilt demo videos)
def _script_build(src: Source, room: int) -> dict[str, Any]:
    return v2_script.build(src)


def _script_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if "scenes" not in result and "script" not in _workflow(parsed):
        return out
    draft = v2_script.read(result)
    if draft is None:
        return _partial(out, parsed, [v2_script.NO_SCRIPT])
    return {**out, "draft": {"title": draft.title, "body": draft.body}, **({"brief": draft.history} if draft.history else {}), **({"truncated": True} if draft.truncated else {})}


v2_registry.register("linkedin-packager", _linkedin_build, _linkedin_read, SPECS["linkedin-packager"])
v2_registry.register("community-answer", _community_build, _community_read, SPECS["community-answer"])
v2_registry.register_variant("checker-short-formats", "community", _community_check_build, v2_community.CHECK_SPEC)
v2_registry.register("script-drafter", _script_build, _script_read, SPECS["script-drafter"])


# ---- AI answers drafter (a short answer page that closes a citation gap: Studio's 'Mkt v2 AI Answer', slot marketing.agent.ai-answer)
def _ai_answer_build(src: Source, room: int) -> dict[str, Any]:
    return v2_ai_answer.build(src)


def _is_ai_answer(parsed: dict[str, Any]) -> bool:
    return "ai answer" in _workflow(parsed).replace("-", " ").replace("_", " ")


def _ai_answer_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if not _is_ai_answer(parsed):
        return out
    read = v2_ai_answer.read(result)
    if read is None:
        return _partial(out, parsed, ["Studio sent back no answer text."])
    if read.problems:
        return _partial(out, parsed, read.problems)
    return {**out, "draft": {"title": read.title, "body": read.body}, **({"brief": read.history} if read.history else {})}


v2_registry.register(v2_ai_answer.NAME, _ai_answer_build, _ai_answer_read, v2_ai_answer.SPEC)


# ---- A module whose own build() starts from the common builder (v2_email calls v2_inputs.shape for its drafter and packager): the registered build is the module's own; a call to shape() from INSIDE it reaches the common builder.
_inside: ContextVar[frozenset[str]] = ContextVar("v2_inside", default=frozenset())


def _outer(name: str, own: Any, inner: Any) -> Any:
    def build(src: Source, room: int) -> dict[str, Any]:
        if name in _inside.get():
            return inner(src, room)
        token = _inside.set(_inside.get() | {name})
        try:
            return own(src)
        finally:
            _inside.reset(token)

    return build


def _email_inner(src: Source, room: int) -> dict[str, Any]:
    spec = SPECS["email-drafter"]
    return {**_head(spec, src), "brief": _brief(src), "limits": dict(LIMITS["email"]), "approved_facts": _facts(src, room), "client_permissions": src.old.get("client_permissions") or []}


def _brevo_inner(src: Source, room: int) -> dict[str, Any]:
    spec = SPECS["brevo-packager"]
    out = {**_head(spec, src), "piece": _piece(src), **_signed(src), "email": {"subject": _text(src.brief.get("subject")) or _piece(src)["title"], "preheader": _text(src.brief.get("preheader"))}, "sender": src.settings.get("brevo_sender") or {}}
    if cta := _cta(src):
        out["cta"] = cta
    if ids := src.settings.get("brevo_list_ids"):
        out["list_ids"] = ids
    return out


def _email_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if "subject" not in result or "body_md" not in result:
        return out
    parts = v2_email.parts_of(result)
    draft = v2_email.read_draft(result)
    if draft is None or parts is None:
        return _partial(out, parsed, ["Studio sent back no email draft (no subject and body)."])
    return {**out, "draft": {"title": draft.title, "body": draft.body}, **({"brief": draft.history} if draft.history else {}), **({"truncated": True} if draft.truncated else {}), "email_parts": parts.stored()}  # kept on the run's brief["email"] for the packager


def _brevo_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if (result.get("package") or {}).get("target") != "brevo" and "brevo" not in _workflow(parsed):
        return out
    packed = v2_email.read_package(result, parsed.get("status"), [str(e) for e in parsed.get("errors") or []])
    return {**out, "package": packed.package} if packed.package else _partial(out, parsed, [f"package: blocked: {packed.blocked}"] if packed.blocked else [])


def _longform_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if _is_ai_answer(parsed) or "longform" not in _workflow(parsed) and not ("body_md" in result and "title" in result and "subject" not in result and "answer_md" not in result):
        return out
    draft = v2_longform.read_longform(result, parsed.get("status"), [str(e) for e in parsed.get("errors") or []])
    if draft is None:
        return _partial(out, parsed, ["Studio sent back no longform text (no body_md)."])
    return {**out, "draft": {"title": draft.title, "body": draft.body}, **({"brief": draft.history} if draft.history else {}), **({"truncated": True} if draft.truncated else {})}


def _framer_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    if (result.get("package") or {}).get("target") != "framer" and "framer" not in _workflow(parsed):
        return out
    framed = v2_framer.read({"status": parsed.get("status"), "errors": parsed.get("errors") or [], "result": result, "contract_version": "1.0", "workflow": parsed.get("workflow")})
    if framed.package:
        return {**out, "package": framed.package}
    return _partial(out, parsed, [f"package: blocked: {framed.blocked}"] if framed.blocked else [])


v2_registry.register("email-drafter", _outer("email-drafter", v2_email.build_draft, _email_inner), _email_read, SPECS["email-drafter"])
v2_registry.register("brevo-packager", _outer("brevo-packager", v2_email.build_package, _brevo_inner), _brevo_read, SPECS["brevo-packager"])
v2_registry.register("longform", lambda src, room: v2_longform.build_longform(src), _longform_read, v2_longform.SPEC)
v2_registry.register("framer-packager", lambda src, room: v2_framer.build(src), _framer_read, Spec(v2_framer.NAME, None, v2_framer.REQUIRED, v2_framer.KEYS))


def _checker_read(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """The long-form Checker (workflow "Mkt v2 Checker", not the short-format one): its verdict, checks and claims are read by the shared check reader; a line no approved fact supports is always flagged, so a pass is lowered to flag (v2_checker's rule). It does not call v2_checker.read (that reads through v2_wire: a loop)."""
    if _workflow(parsed).strip() != "mkt v2 checker" or not isinstance(out.get("check"), dict):
        return out
    check = out["check"]
    lines = v2_checker.unsupported_lines(check)
    check = {**check, "unsupported_lines": lines}
    if lines and check.get("verdict") == "pass":
        n = len(lines)
        check["verdict"], check["summary"] = "flag", f"Checker: flag. {n} line{'s' if n != 1 else ''} not supported by an approved fact (the Checker's own verdict was pass)."
    return {**out, "check": check}


v2_registry.register("checker", lambda src, room: v2_checker.build(src), _checker_read, v2_checker.SPEC)
