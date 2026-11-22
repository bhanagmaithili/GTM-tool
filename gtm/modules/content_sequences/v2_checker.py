"""The long-form Checker (Studio agent ``checker``, slot marketing.agent.checker, workflow "Mkt v2 Checker") for Blog, Comparison, Pillar pages and Case studies (hand H5c, 22 Nov 2026).

Until now a re-check on these channels sent the old pipeline payload (42 keys with site_map, source_library, competitor claims: over Studio's size check, and with no ``brief``). ``build`` makes the lean input the same way the
short-format checker's is made (v2_inputs): the piece as it reads now, the slot's brief, the approved facts re-keyed F1.., the client permissions and the word limit, and nothing else. A case study also carries its customer, that
customer's own facts first, and what the customer allowed (v2_casestudy); a customer who may not be named is never named.
``read`` takes the Checker's answer ({verdict, checks[6], claims[], open_questions[]}) into the CRM's own check shape with the same reader the short checker uses, so the panel, the stamp and Re-check behave the same.
A missing input is refused by name before any call; so is a text too long to check in one call. Nothing here sends, writes or spends.

What the Marketing agent's contract says of this workflow is one line ("unchanged from my DONE entry"; that entry is not in the extract the CRM has), so the input below follows what IS written for every v2 workflow (crm_run_id,
format, channel, approved_facts), the short checker's own fields, and Studio's size check. If its entry names a field differently, it is one key here."""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences import v2_casestudy, v2_results, v2_wire
from gtm.modules.content_sequences.v2_inputs import Refused, Source, size_of
from gtm.modules.content_sequences.v2_specs import BRIEF, Spec

NAME = "checker"
WORKFLOW = "Mkt v2 Checker"
# Studio's long-form branches read exactly article, page or comparison (pipeline.STUDIO_FORMAT); a case study is checked as an article, and says what it is in piece.kind.
FORMATS = {"article": "article", "page": "page", "listing": "page", "comparison_page": "comparison", "case_study": "article"}
KINDS = tuple(FORMATS)
KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "brief", "approved_facts", "client_permissions", "limits", "customer")
SPEC = Spec(NAME, None, ("format", "channel", "piece.title", "piece.body_md", "approved_facts", *BRIEF), KEYS)
MAX_WORDS = 6000  # the top of the Longform drafter's range (2000 to 6000): the check is never stricter than the longest text the drafter may be asked for. A channel's own limit (settings["max_words"]) wins.
# Studio's input check for the Checker refuses more than 80,000 characters, and the Marketing agent counts the text twice (CP1, 22 Nov): what is measured here is the payload plus the text once more, kept under 74,000.
STUDIO_MAX = 80_000
BUDGET = 74_000
TOO_LONG = "Not sent to Studio: the text is too long to check in one call ({n:,} characters as Studio counts them, limit {limit:,}). Shorten it or split the page. Nothing was spent."


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _brief(src: Source) -> dict[str, Any]:
    raw = src.brief
    out = {"topic": _text(raw.get("topic")) or _text(src.theme), "reader": _text(raw.get("reader")), "angle": _text(raw.get("angle")), "call_to_action": _text(raw.get("call_to_action") or raw.get("cta")),
           "proof_points": [p for p in raw.get("proof_points") or [] if _text(p)]}  # fmt: skip
    return {k: v for k, v in out.items() if v}  # the CRM's own brief keys (notes, timing, planned_on, keywords) never go


def _piece(src: Source) -> dict[str, Any]:
    p = src.old.get("piece") or {}
    out = {"title": _text(p.get("title")), "body_md": _text(p.get("body_md") or p.get("body")), "kind": _text(p.get("kind")) or _text(src.kind)}
    return {k: v for k, v in out.items() if v}


def _facts(src: Source, room: int, first: tuple[str, ...] = ()) -> list[dict[str, str]]:
    """[{id: F1.., fact}] as many as fit in ``room`` characters, the ``first`` fact ids (a case study's own customer's) before the rest; ``src.fact_ids`` keeps F1.. -> the CRM's fact id, so a claim's source can be linked back."""
    rows = [f for f in src.old.get("approved_facts") or [] if isinstance(f, dict)]
    rows.sort(key=lambda f: str(f.get("fact_id") or f.get("id") or "") not in first)  # stable: the customer's own first, each group in the order the CRM chose them (newest first)
    out, used, ids = [], 2, {}
    for f in rows:
        real, text = str(f.get("fact_id") or f.get("id") or ""), str(f.get("text") or f.get("fact") or f.get("statement") or "")
        item = {"id": f"F{len(out) + 1}", "fact": text}
        size = len(json.dumps(item, default=str)) + 2
        if not real or not text or used + size > room:
            continue
        out.append(item)
        ids[item["id"]] = real
        used += size
    src.fact_ids.clear()
    src.fact_ids.update(ids)
    return out


def _fmt(src: Source) -> str | None:
    kind = _text((src.old.get("piece") or {}).get("kind")) or _text(src.kind) or ""
    return FORMATS.get(kind)


def handles(kind: str | None) -> bool:
    """A piece kind this Checker reads: article, page, listing, comparison page, case study. A post, newsletter, script or community answer goes to checker-short-formats."""
    return (kind or "") in FORMATS


def _weight(out: dict[str, Any]) -> int:
    return size_of(out) + len((out.get("piece") or {}).get("body_md") or "")  # as Studio counts it: the text twice


def build(src: Source) -> dict[str, Any]:
    """The Checker's input for one long-form piece. ``Refused`` (the plain pre-send reason) when a required field is empty, the piece is not a long-form kind, a case study's customer inputs are missing, or the text is too long."""
    fmt = _fmt(src)
    if fmt is None:
        raise Refused(f"Not sent to Studio: the long-form Checker reads articles, pages, comparison pages and case studies, not a '{src.kind or 'piece'}'. Nothing was spent.")
    case = v2_casestudy.inputs(src) if v2_casestudy.is_case_study(src) else None  # refuses by name when the customer, their facts or their permission are missing
    limit = src.settings.get("max_words")
    out: dict[str, Any] = {"channel": src.channel, "channel_type": src.channel_type, "step": src.step or "recheck", "format": fmt, "piece": _piece(src), "brief": _brief(src),
                           "client_permissions": case["client_permissions"] if case else [dict(p) for p in src.old.get("client_permissions") or [] if isinstance(p, dict)],
                           "limits": {"max_words": int(limit) if isinstance(limit, int) and limit > 0 else MAX_WORDS}}  # fmt: skip
    first = tuple(case["fact_ids"]) if case else ()
    if case:
        out["customer"] = case["customer"]
    out["approved_facts"] = []
    fixed = _weight(out)
    if fixed > BUDGET:
        raise Refused(TOO_LONG.format(n=fixed, limit=STUDIO_MAX))
    out["approved_facts"] = _facts(src, BUDGET - fixed, first)
    while out["approved_facts"] and _weight(out) > BUDGET:  # whatever the estimate missed: drop the last until it fits
        out["approved_facts"].pop()
        src.fact_ids.pop(f"F{len(out['approved_facts']) + 1}", None)
    if case:  # the customer's own facts by the id Studio sees; a case study with none of them left in the input is not checkable
        out["customer"] = {**out["customer"], "fact_ids": [seen for seen, real in src.fact_ids.items() if real in first]}
        if not out["customer"]["fact_ids"]:
            raise Refused(v2_casestudy.NO_FACTS.format(who="this customer"))
    out = {k: v for k, v in out.items() if k in SPEC.keys}
    if gone := missing(out):
        raise Refused(contract.pre_send_message(_contract(), gone))
    return out


def _contract() -> contract.Contract:
    return contract.Contract(action="v2", channel_type=NAME, required=SPEC.required, any_of=(), needs_title=False, min_chars=0, max_chars=0)


def missing(payload: dict[str, Any]) -> list[str]:
    """The required inputs that are empty, by their dotted names (an empty list counts as empty: approved_facts [], brief.proof_points [])."""
    return contract.missing_input(_contract(), payload)


def dry_run(src: Source) -> dict[str, Any]:
    """Read only, as v2_inputs.dry_run: key names and the characters in each, the total as Studio counts it, what is missing and the refusal if any. Never a value."""
    probe = replace(src, fact_ids={})
    try:
        out, problem = build(probe), None
    except Refused as why:
        out, problem = {}, str(why)
    return {"agent": NAME, "keys": {k: len(json.dumps(v, ensure_ascii=False)) for k, v in out.items()}, "total_chars": size_of(out) if out else 0, "counted_by_studio": _weight(out) if out else 0, "limit": STUDIO_MAX,
            "missing": missing(out) if out else [], "refusal": problem, "legacy": False}  # fmt: skip


def read(answer: dict[str, Any] | None) -> dict[str, Any] | None:
    """The Checker's callback answer as the CRM's own check ({verdict pass|flag|fail, checks with their flags, claims, open_questions, summary}); None when it carries no verdict (a failed or fail-fast answer: see ``problem``).
    Takes the whole envelope, or its ``result`` alone."""
    env = v2_results.unwrap(answer)
    parsed = answer if isinstance(answer, dict) else {}
    result = env.result if env is not None else parsed.get("result") if isinstance(parsed.get("result"), dict) else parsed
    return v2_wire.lift(parsed if env is not None else {}, result if isinstance(result, dict) else {}, {}).get("check")


def problem(answer: dict[str, Any] | None) -> str | None:
    """Why a failed or partial answer is no check, in Studio's own words; None for a succeeded one."""
    return v2_results.failure_reason(v2_results.unwrap(answer))
