"""Readers for the Marketing v2 Studio workflows' answers (contract_version 1.0). PURE functions: no database, no network, no import of agent.py / results.py / agent_contract.py, nothing is sent or spent here. The code that takes an
answer in (agent.finish, results) calls these and decides what to store; this file only says what an answer MEANS.

The shared envelope: ``{workflow, crm_run_id, status succeeded|partial|failed, errors[], contract_version, result{}, usage{}}``. The ``result`` differs per workflow:
  * Social Drafter   ``posts[{label, text, hook, hashtags, char_count, claims_used}]``, ``open_questions``, ``markers_left``, ``truncated``  -> ``draft_from``
  * Checker (short formats) ``verdict``, ``checks[]``, ``claims[]``, ``open_questions[]``                                                      -> ``check_from``
  * The packagers    ``package{...}`` or, when the text still has [to confirm] / [number to confirm] / [S:...] / TODO: status partial, errors ``package: blocked: <reason>``, ``blocked`` true, no package -> ``package_from``
  * A failed envelope: ``errors[]`` in words; a fail-fast input check has ``usage.agent_calls == 0`` (no model call was made)                                                  -> ``failure_reason``
Every function accepts odd input (None, empty, wrong types) and answers None / an empty value instead of raising.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

CONTRACT_VERSION = "1.0"
WRAPPERS = ("data", "output")  # a result sometimes arrives wrapped (as pipeline.answer also allows)
NO_PACKAGE = "The packager returned no package"


@dataclass(frozen=True)
class Envelope:
    workflow: str
    crm_run_id: str
    status: str
    errors: list[str]
    result: dict[str, Any]
    usage: dict[str, Any]
    contract_version: str


@dataclass(frozen=True)
class DraftOut:
    title: str
    body: str
    history: str
    variants: list[dict[str, Any]] = field(default_factory=list)
    truncated: bool = False
    markers_left: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CheckOut:
    verdict: str
    checks: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    open_questions: list[str]
    summary: str


@dataclass(frozen=True)
class PackageOut:
    package: dict[str, Any] | None
    blocked: str | None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _words(items: Any) -> list[str]:
    """A list of strings, or of {reason|message|error|text|claim|question} dicts, as plain strings."""
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, str):
            line = item.strip()
        elif isinstance(item, dict):
            line = next((_text(item[k]) for k in ("reason", "message", "error", "text", "claim", "question") if _text(item.get(k))), "")
        else:
            line = ""
        if line:
            out.append(line)
    return out


def unwrap(output: Any) -> Envelope | None:
    """The v2 envelope in a callback answer (JSON text, possibly double-encoded, or a dict, possibly wrapped), or None when it is not one. ``usage`` is read from the envelope's top level, else from ``result.usage``."""
    found = output
    for _ in range(4):
        if isinstance(found, str):
            try:
                found = json.loads(found)
            except ValueError:
                return None
            continue
        if not isinstance(found, dict):
            return None
        if "workflow" in found or "contract_version" in found or ("status" in found and isinstance(found.get("result"), dict)):
            break
        wrapped = next((found[k] for k in WRAPPERS if k in found), None)
        if wrapped is None:
            return None
        found = wrapped
    else:
        return None
    if not isinstance(found, dict):
        return None
    result = found.get("result") if isinstance(found.get("result"), dict) else {}
    usage = found.get("usage") if isinstance(found.get("usage"), dict) else (result.get("usage") if isinstance(result.get("usage"), dict) else {})
    return Envelope(workflow=_text(found.get("workflow")), crm_run_id=_text(found.get("crm_run_id")), status=_text(found.get("status")).lower(), errors=_words(found.get("errors")),
                    result=result, usage=usage, contract_version=_text(found.get("contract_version")))


def is_v2(output: Any) -> bool:
    env = unwrap(output)
    return env is not None and (env.contract_version == CONTRACT_VERSION or env.workflow.lower().startswith("mkt v2"))


def failure_reason(env: Envelope | None) -> str | None:
    """Why a failed or partial envelope is no good, in plain words (Studio's own words from errors[]); None for a succeeded one. A fail-fast input check (usage.agent_calls == 0) says no model call was made."""
    if env is None or env.status not in ("failed", "partial", "error"):
        return None
    said = "; ".join(env.errors)
    if env.status == "partial":
        return f"Studio only partly finished: {said}" if said else "Studio only partly finished"
    calls = env.usage.get("agent_calls")
    if calls == 0:
        return f"Studio rejected the input before any model call: {said}" if said else "Studio rejected the input before any model call"
    return said or "Studio marked the run failed"


def draft_from(result: dict[str, Any] | None, topic: str | None = None) -> DraftOut | None:
    """A social draft: ``posts[0].text`` is the body, the title is its label, else its hook, else the topic ('' when none: a social post has no title block). Extra posts (variants), hashtags, the character count,
    the claims it used, open questions, markers left and a cut-off flag go into a readable history text. None when there is no post with text."""
    result = result if isinstance(result, dict) else {}
    posts = [p for p in result.get("posts") or [] if isinstance(p, dict)] if isinstance(result.get("posts"), list) else []
    first = posts[0] if posts else None
    body = _text(first.get("text")) if first else ""
    if not first or not body:
        return None
    title = _text(first.get("label")) or _text(first.get("hook")) or _text(topic)
    variants = posts[1:]
    truncated = bool(result.get("truncated"))
    markers = _words(result.get("markers_left"))
    lines: list[str] = []
    if tags := [t for t in first.get("hashtags") or [] if isinstance(t, str) and t.strip()]:
        lines.append("Hashtags: " + " ".join(t.strip() for t in tags))
    if isinstance(first.get("char_count"), int):
        lines.append(f"Length: {first['char_count']} characters")
    if claims := _words(first.get("claims_used")):
        lines.append("Claims used: " + "; ".join(claims))
    for n, variant in enumerate(variants, start=2):
        if _text(variant.get("text")):
            lines.append(f"Variant {n}{' (' + _text(variant.get('label')) + ')' if _text(variant.get('label')) else ''}:\n{_text(variant.get('text'))}")
    if questions := _words(result.get("open_questions")):
        lines.append("Open questions: " + "; ".join(questions))
    if markers:
        lines.append("Markers left in the text: " + "; ".join(markers))
    if truncated:
        lines.append("The draft may be cut off.")
    return DraftOut(title=title, body=body, history="\n".join(lines), variants=variants, truncated=truncated, markers_left=markers)


def check_from(result: dict[str, Any] | None) -> CheckOut | None:
    """The Checker's merged answer: ``verdict`` (pass, warn or flag as 'flag', fail), ``checks[]``, ``claims[]``, ``open_questions[]``, with one plain summary line. None when it carries no verdict."""
    r = result if isinstance(result, dict) else {}
    raw = _text(r.get("verdict")).lower()
    verdict = {"warn": "flag", "warning": "flag", "flag": "flag", "pass": "pass", "fail": "fail"}.get(raw)
    if verdict is None:
        return None
    checks = [c for c in r.get("checks") or [] if isinstance(c, dict)] if isinstance(r.get("checks"), list) else []
    claims = [c for c in r.get("claims") or [] if isinstance(c, dict)] if isinstance(r.get("claims"), list) else []
    bad = [c for c in checks if _text(c.get("result")).lower() in ("fail", "warn", "flag")]
    unsupported = [c for c in claims if c.get("supported") is False]
    line = f"Checker: {verdict}."
    if bad:
        line += f" {len(bad)} of {len(checks)} checks need attention: " + "; ".join(f"{_text(c.get('id')) or 'check'} ({_text(c.get('detail')) or _text(c.get('result'))})" for c in bad) + "."
    if unsupported:
        line += f" {len(unsupported)} claim{'s' if len(unsupported) != 1 else ''} not supported by the approved facts."
    return CheckOut(verdict=verdict, checks=checks, claims=claims, open_questions=_words(r.get("open_questions")), summary=line)


PLACEHOLDER = re.compile(r"placeholder|\[\s*CTA link\s*\]|\{\{\s*LINK\s*\}\}", re.I)
PLACEHOLDER_WORDS = "The text still has a link placeholder ([CTA link] or {{LINK}}) and no call-to-action link was given. Add the link, or take the placeholder out of the text."


def package_from(result: dict[str, Any] | None, status: str | None = None, errors: list[str] | None = None) -> PackageOut:
    """A packager's answer: the package as sent (linkedin, internal-chat, brevo or framer), or why there is none. ``blocked`` carries the reason when ``result.blocked`` is true, an error says 'package: blocked: <reason>', or the
    status is partial with no package. A SUCCEEDED answer with no ``result.package`` is blocked with NO_PACKAGE: the raw envelope is never taken as the package."""
    r = result if isinstance(result, dict) else {}
    package = r.get("package") if isinstance(r.get("package"), dict) and r.get("package") else None
    said = [e for e in (errors or []) if isinstance(e, str) and e.strip()]
    reason = next((e.split("blocked:", 1)[1].strip() for e in said if "package: blocked" in e.lower() and "blocked:" in e), "")
    if r.get("blocked") or reason:
        why = reason or _text(r.get("blocked_reason")) or "The packager blocked the package"
        return PackageOut(None, PLACEHOLDER_WORDS if PLACEHOLDER.search(why) else why)
    if package is not None:
        return PackageOut(package, None)
    if (status or "").lower() == "partial":
        return PackageOut(None, "; ".join(said) or "The packager only partly finished")
    return PackageOut(None, NO_PACKAGE)
