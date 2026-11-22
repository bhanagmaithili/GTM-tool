"""The long-form Checker (Studio agent ``checker``, slot marketing.agent.checker, workflow "Mkt v2 Checker") for Blog, Comparison, Pillar pages and Case studies (hand H5c, 22 Nov 2026).

Until now a re-check on these channels sent the old pipeline payload (42 keys with site_map, source_library, competitor claims: over Studio's size check, and with no ``brief``). ``build`` makes the lean input the same way the
short-format checker's is made (v2_inputs): the piece as it reads now, the slot's brief, the approved facts re-keyed F1.., the client permissions and the word limit, and nothing else. A case study also carries its customer, that
customer's own facts first, and what the customer allowed (v2_casestudy); a customer who may not be named is never named.
``read`` takes the Checker's answer ({verdict, checks[6], claims[], open_questions[]}) into the CRM's own check shape with the same reader the short checker uses, so the panel, the stamp and Re-check behave the same.
A missing input is refused by name before any call; so is a text too long to check in one call. Nothing here sends, writes or spends.

The contract is the Marketing agent's DONE entry (21 Nov) and its real sample fx-chk-real-1: required crm_run_id (the sender adds it), format (article, page, comparison, case_study), channel, piece{title, body_md}, the brief
fields and approved_facts; the sample also carries step "check", brief.notes, voice{tone, person}, limits{max_words} and client_permissions; input max 80,000 characters. Studio copies any other key through to the model, so nothing
else is sent except, for a case study, ``customer``. In the sample approved_facts are PLAIN STRINGS and a claim's source reads "approved_facts[0]"; whether {id, fact} is also accepted is not confirmed, so ``FACTS_AS`` is the one switch."""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences import v2_casestudy, v2_longform, v2_results, v2_wire
from gtm.modules.content_sequences.v2_inputs import Refused, Source, size_of
from gtm.modules.content_sequences.v2_specs import BRIEF, Spec

NAME = "checker"
WORKFLOW = "Mkt v2 Checker"
# The Checker's own format words (its DONE entry: the drafter's article, page, comparison "plus case_study").
FORMATS = {"article": "article", "page": "page", "listing": "page", "comparison_page": "comparison", "case_study": "case_study"}
KINDS = tuple(FORMATS)
STEP = "check"  # the contract's word for this step; the CRM's own stage name (recheck) never goes
FACTS_AS = "strings"  # "strings": approved_facts is a list of plain strings, as in the real sample; "objects": [{id: F1.., fact}] like the short-format workflows. One switch, until the Marketing agent confirms.
KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "brief", "voice", "approved_facts", "client_permissions", "limits", "customer")
SPEC = Spec(NAME, None, ("format", "channel", "piece.title", "piece.body_md", "approved_facts", *BRIEF), KEYS)
MAX_WORDS = 3000  # the Longform drafter's own default (max 6000), and what the real sample sent. The limit the drafter was actually given (settings["max_words"]) wins, so the check holds the text to the same number.
# Studio's input check for the Checker refuses more than 80,000 characters. It counted the text twice until the Marketing agent fixed that (22 Nov, 09:20): the payload is now measured once, as the sender serialises it, and kept
# under 78,000 to leave room for crm_run_id and the sender's own keys. (v2_specs' flat 20,000 budget does not apply to this workflow; CP1 owns the per-workflow constant there.)
STUDIO_MAX = 80_000
BUDGET = 78_000
TOO_LONG = "Not sent to Studio: the text is too long to check in one call ({n:,} characters as Studio counts them, limit {limit:,}). Shorten it or split the page. Nothing was spent."


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _brief(src: Source) -> dict[str, Any]:
    raw = src.brief
    out = {"topic": _text(raw.get("topic")) or _text(src.theme), "reader": _text(raw.get("reader")), "angle": _text(raw.get("angle")), "call_to_action": _text(raw.get("call_to_action") or raw.get("cta")),
           "proof_points": [p.strip() for p in raw.get("proof_text") or raw.get("proof_points") or [] if _text(p)]}  # fmt: skip  # the claim text the owner typed wins over the ticked labels (H6)
    out["notes"] = _text(src.settings.get("brief_notes"))  # ONLY what the wiring hands in for the Checker (a comparison page's "Not stated publicly" rule); the slot's own notes, timing, planned_on and keywords are the CRM's and never go
    return {k: v for k, v in out.items() if v}


def _piece(src: Source) -> dict[str, Any]:
    p = src.old.get("piece") or {}
    out = {"title": _text(p.get("title")), "body_md": _text(p.get("body_md") or p.get("body"))}
    return {k: v for k, v in out.items() if v}


def _voice(src: Source) -> dict[str, str] | None:
    """{tone, person} as the Checker's voice check reads it: what the wiring hands in (the same voice the drafter was given), else the channel's voice by its readable name as the tone. Nothing is invented: no voice on record, no key."""
    given = src.settings.get("voice")
    if isinstance(given, dict):
        return {k: v for k in ("tone", "person") if (v := _text(given.get(k)))} or None
    tone = _text(src.old.get("voice_style_label")) or _text(src.old.get("voice_style"))
    return {"tone": tone} if tone else None


def _facts(src: Source, room: int, first: tuple[str, ...] = ()) -> list[Any]:
    """The approved facts, as many as fit in ``room`` characters, the ``first`` fact ids (a case study's own customer's) before the rest: plain strings, or [{id: F1.., fact}] (``FACTS_AS``). ``src.fact_ids`` keeps what Studio will
    call each one ("approved_facts[0]".., or F1..) -> the CRM's fact id, so a claim's source can be linked back."""
    rows = [f for f in src.old.get("approved_facts") or [] if isinstance(f, dict)]
    rows.sort(key=lambda f: str(f.get("fact_id") or f.get("id") or "") not in first)  # stable: the customer's own first, each group in the order the CRM chose them (newest first)
    out, used, ids = [], 2, {}
    for f in rows:
        real, text = str(f.get("fact_id") or f.get("id") or ""), str(f.get("text") or f.get("fact") or f.get("statement") or "")
        item: Any = text if FACTS_AS == "strings" else {"id": f"F{len(out) + 1}", "fact": text}
        size = len(json.dumps(item, default=str)) + 2
        if not real or not text or used + size > room:
            continue
        ids[_ref(len(out))] = real
        out.append(item)
        used += size
    src.fact_ids.clear()
    src.fact_ids.update(ids)
    return out


def _add_rivals(src: Source, out: dict[str, Any]) -> None:
    """A comparison page's typed rival research (the same blocks the Longform drafter was given: v2_longform.rival_blocks, each prefixed '<rival>: ') as approved facts AFTER the CRM's own, as many as fit the budget, so a claim the
    notes support has a fact to match and one they do not still fails. No notes, no blocks; any other format is untouched."""
    if _fmt(src) != "comparison":
        return
    rival = v2_longform.competitor_of(src) or "the competitor"
    facts = out["approved_facts"]
    for body in v2_longform.rival_blocks(src):
        line = f"{rival}: {body}"
        facts.append(line if FACTS_AS == "strings" else {"id": f"F{len(facts) + 1}", "fact": line})
        if _weight(out) > BUDGET:
            facts.pop()  # does not fit: skipped (a rival block has no CRM fact id, so nothing links back)


def _ref(index: int) -> str:
    """What Studio calls the fact at this place in the list, in a claim's ``source``."""
    return f"approved_facts[{index}]" if FACTS_AS == "strings" else f"F{index + 1}"


def _fmt(src: Source) -> str | None:
    kind = _text((src.old.get("piece") or {}).get("kind")) or _text(src.kind) or ""
    return FORMATS.get(kind)


def handles(kind: str | None) -> bool:
    """A piece kind this Checker reads: article, page, listing, comparison page, case study. A post, newsletter, script or community answer goes to checker-short-formats."""
    return (kind or "") in FORMATS


def _weight(out: dict[str, Any]) -> int:
    return size_of(out)  # as Studio counts it: the serialised input, once


def build(src: Source) -> dict[str, Any]:
    """The Checker's input for one long-form piece. ``Refused`` (the plain pre-send reason) when a required field is empty, the piece is not a long-form kind, a case study's customer inputs are missing, or the text is too long."""
    fmt = _fmt(src)
    if fmt is None:
        raise Refused(f"Not sent to Studio: the long-form Checker reads articles, pages, comparison pages and case studies, not a '{src.kind or 'piece'}'. Nothing was spent.")
    case = v2_casestudy.inputs(src) if v2_casestudy.is_case_study(src) else None  # refuses by name when the customer, their facts or their permission are missing
    limit = src.settings.get("max_words")
    out: dict[str, Any] = {"channel": src.channel, "channel_type": src.channel_type, "step": STEP, "format": fmt, "piece": _piece(src), "brief": _brief(src),
                           "client_permissions": case["client_permissions"] if case else [dict(p) for p in src.old.get("client_permissions") or [] if isinstance(p, dict)],
                           "limits": {"max_words": int(limit) if isinstance(limit, int) and limit > 0 else MAX_WORDS}}  # fmt: skip
    if voice := _voice(src):
        out["voice"] = voice
    first = tuple(case["fact_ids"]) if case else ()
    if case:
        out["customer"] = case["customer"]
    out["approved_facts"] = []
    fixed = _weight(out)
    if fixed > BUDGET:
        raise Refused(TOO_LONG.format(n=fixed, limit=STUDIO_MAX))
    out["approved_facts"] = _facts(src, BUDGET - fixed, first)
    _add_rivals(src, out)
    while out["approved_facts"] and _weight(out) > BUDGET:  # whatever the estimate missed: drop the last until it fits
        out["approved_facts"].pop()
        src.fact_ids.pop(_ref(len(out["approved_facts"])), None)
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


def unsupported_lines(check: dict[str, Any] | None) -> list[str]:
    """The lines of the text that no approved fact supports, quoted as the Checker quoted them (its ``claims[]`` with supported false)."""
    return [line for c in (check or {}).get("claims") or [] if isinstance(c, dict) and c.get("supported") is False and (line := str(c.get("claim") or "").strip())]


def read(answer: dict[str, Any] | None) -> dict[str, Any] | None:
    """The Checker's callback answer as the CRM's own check ({verdict pass|flag|fail, checks with their flags, claims, open_questions, summary, unsupported_lines}); None when it carries no verdict (a failed or fail-fast answer:
    see ``problem``). Takes the whole envelope, or its ``result`` alone.

    A line no approved fact supports is always flagged with the line quoted (Rakesh's requirement, 22 Nov): each is a flag on the "Claims" row (v2_wire) with the line as its evidence, they are listed in ``unsupported_lines``,
    and a verdict of pass is lowered to flag when there is one, so a text with an unsupported line never reads as clean."""
    env = v2_results.unwrap(answer)
    parsed = answer if isinstance(answer, dict) else {}
    result = env.result if env is not None else parsed.get("result") if isinstance(parsed.get("result"), dict) else parsed
    check = v2_wire.lift(parsed if env is not None else {}, result if isinstance(result, dict) else {}, {}).get("check")
    if not isinstance(check, dict):
        return None
    lines = unsupported_lines(check)
    check = {**check, "unsupported_lines": lines}
    if lines and check.get("verdict") == "pass":
        n = len(lines)
        check["verdict"], check["summary"] = "flag", f"Checker: flag. {n} line{'s' if n != 1 else ''} not supported by an approved fact (the Checker's own verdict was pass)."
    return check


def problem(answer: dict[str, Any] | None) -> str | None:
    """Why a failed or partial answer is no check, in Studio's own words; None for a succeeded one."""
    return v2_results.failure_reason(v2_results.unwrap(answer))
