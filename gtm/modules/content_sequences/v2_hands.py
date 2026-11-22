"""The other channels' v2 workflows plugged into the registry (v2_registry) in one place: LinkedIn packager (v2_linkedin), community answer drafter and its short checker (v2_community), script drafter (v2_script). Each hand's module builds its own input and reads
its own answer; this file only registers them and puts what each reader finds into the CRM's own answer shape (draft, notes, a partial status with its reasons). A reader acts only on its own workflow's result, so every registered reader can see every v2 answer.
Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_community, v2_linkedin, v2_registry, v2_script
from gtm.modules.content_sequences.v2_common import Source
from gtm.modules.content_sequences.v2_specs import SPECS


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
    if "answer_md" not in result:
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
