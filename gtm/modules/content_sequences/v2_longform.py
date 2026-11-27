"""Studio v2 Longform: input builder and answer reader (Marketing agent's contract, 22 Nov, MKT-V2-INPUT-CONTRACT-22NOV.md section 5). The old pipeline payload (42 keys, over 60 000 characters) is NOT sent to them: each gets
only the keys it lists. Longform: crm_run_id, channel, channel_type, step, format, brief{topic, reader, angle, call_to_action, proof_points, notes}, voice, voice_style, limits{max_words 2000..6000}, approved_facts. ``approved_facts`` are plain strings (the Marketing agent's real longform runs; Studio's claims_used[].source then reads ``approved_facts[i]``); flip FACTS_AS_OBJECTS to send {id, fact} like the short formats.
PURE: nothing here sends, writes or spends. ``dry_run`` returns key names and character counts only, never values. Not wired in here: the registry (CP1) takes SPECS / BUILDERS / READERS."""
from __future__ import annotations

import json
import re
from typing import Any

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences.v2_inputs import Refused, Source, size_of
from gtm.modules.content_sequences.v2_results import DraftOut
from gtm.modules.content_sequences.v2_specs import MAX_CHARS, Spec

FACTS_AS_OBJECTS = False  # one-line switch: True sends [{id: F1.., fact}] and fact_ids maps F1.. -> fact_id
BUDGET = 54_000  # longform: Studio refuses over 60 000 characters
DEFAULT_VOICE = {"tone": "plain, direct, no hype", "person": "we"}  # the Marketing agent's own tested sample voice; used only when no author samples are recorded
MIN_WORDS, DEFAULT_WORDS, MAX_WORDS = 2000, 2000, 6000
LONG_FORMAT = {"article": "article", "page": "page", "pillar": "page", "listing": "page", "comparison_page": "comparison", "comparison": "comparison", "case_study": "article"}
COMPARISON_RULE = ("Comparison rule: write only rival facts that are in approved_facts. Any other thing about the competitor is written as 'not stated publicly'. Never guess, estimate or infer a competitor's feature, price or number.")
PILLAR_NOTE = "Long-form pillar-style article. Go deep and be complete; keep to the approved facts."
BRIEF = ("brief.topic", "brief.reader", "brief.angle", "brief.proof_points")  # the call to action is optional (Marketing agent, 22 Nov 15:35 IST): sent only when there is one
MARKERS = re.compile(r"\[(?:to confirm|number to confirm|S:[^\]]*)\]|\bTODO\b", re.I)
SPEC = Spec("longform", None, ("format", "channel", "approved_facts", "voice", *BRIEF), ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "voice", "voice_style", "limits", "approved_facts"))
SPECS: dict[str, Spec] = {"longform": SPEC}


def text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def contract_of(spec: Spec) -> contract.Contract:
    return contract.Contract(action="v2", channel_type=spec.name, required=spec.required, any_of=(), needs_title=False, min_chars=0, max_chars=0)


def missing(spec: Spec, payload: dict[str, Any]) -> list[str]:
    return contract.missing_input(contract_of(spec), payload)


def kind_of(src: Source) -> str:
    """The piece kind, else a kind read from the channel name (a pillar page, a comparison page, a case study); article when nothing says."""
    if src.kind in LONG_FORMAT:
        return src.kind or "article"
    c = f"{src.channel} {src.channel_type}".lower()
    return "comparison_page" if "comparison" in c else "case_study" if "case stud" in c else "page" if "pillar" in c or "page" in c else "article"


def is_comparison(src: Source) -> bool:
    return LONG_FORMAT[kind_of(src)] == "comparison"


def competitor_of(src: Source) -> str | None:
    return text(src.old.get("competitor")) or text((src.old.get("request") or {}).get("competitor")) or text(src.brief.get("competitor"))  # the slot brief's own key last (mkt-intent)


def rival_blocks(src: Source) -> list[str]:
    """The rival's text blocks, in this order and without repeats: the CRM's competitor_claims, the slot brief's competitor_notes (one block per source, blank-line separated), then competitor_research (a string, or a list of strings / {text|summary|claim})."""
    raw: list[Any] = list(src.old.get("competitor_claims") or [])
    notes = src.brief.get("competitor_notes")
    raw += [b for b in re.split(r"\n\s*\n", notes)] if isinstance(notes, str) else []
    research = src.old.get("competitor_research")
    raw += [research] if isinstance(research, str) else list(research) if isinstance(research, list) else []
    out: list[str] = []
    for c in raw:
        body = text(c) if isinstance(c, str) else next((text(c[k]) for k in ("text", "summary", "claim", "statement") if isinstance(c, dict) and text(c.get(k))), None)
        if body and body not in out:
            out.append(body)
    return out


TEAM_NOTE = "Provided by the team that ran the implementation (PCS), not approved client facts: use it for context and structure, and take every number from the approved facts."


def _questions_note(src: Source) -> str:
    """The questions the author picked on the slot, for the writer's brief notes; empty when none."""
    asked = [" ".join(q.split()) for q in src.brief.get("questions") or [] if isinstance(q, str) and q.strip()]
    return "Questions readers ask that this piece should answer: " + " | ".join(asked[:20]) if asked else ""


def _case_study_notes(src: Source) -> str:
    """The case study inputs the PCS team typed on the slot (customer context, implementation notes, the metrics they checked), in one string for the brief's notes; empty for any other slot or when nothing was typed."""
    case = src.brief.get("case_study")
    if not isinstance(case, dict):
        return ""
    parts = [f"{label}: {text(case.get(key))}" for label, key in (("Customer context", "customer_context"), ("Implementation notes", "implementation_notes")) if text(case.get(key))]
    metrics = [m.strip() for m in case.get("verified_metrics") or [] if text(m)]
    if metrics:
        parts.append("Results the team checked: " + "; ".join(metrics))
    return f"{TEAM_NOTE} " + " ".join(parts) if parts else ""


def brief_of(src: Source) -> dict[str, Any]:
    raw = src.brief
    out: dict[str, Any] = {"topic": text(raw.get("topic")) or text(src.theme), "reader": text(raw.get("reader")), "angle": text(raw.get("angle")), "call_to_action": text(raw.get("call_to_action") or raw.get("cta")),
                           "proof_points": [p.strip() for p in raw.get("proof_text") or raw.get("proof_points") or [] if text(p)]}  # the claim text the owner typed wins over the ticked labels (H6)
    notes = [COMPARISON_RULE if is_comparison(src) else "", PILLAR_NOTE if "pillar" in f"{src.channel} {src.channel_type}".lower() else ""]
    notes.append(_questions_note(src))  # the long-tail questions the author picked for this piece
    notes.append(_case_study_notes(src))  # a case study slot: what the PCS team typed, as the team's own words
    out["notes"] = " ".join(n for n in notes if n)  # the CRM's own slot notes never go
    return {k: v for k, v in out.items() if v}


def voice_of(src: Source) -> dict[str, Any]:
    if isinstance(src.old.get("voice"), dict) and src.old["voice"]:
        return src.old["voice"]
    av = src.old.get("author_voice") or {}
    samples = [s["text"] if isinstance(s, dict) else str(s) for s in av.get("samples") or [] if (s.get("text") if isinstance(s, dict) else s)]
    author = text((src.old.get("byline") or {}).get("name"))
    return {k: v for k, v in {"author": author, "samples": samples[:3]}.items() if v} if samples else dict(DEFAULT_VOICE)


def facts_of(src: Source, room: int) -> list[Any]:
    """The approved facts (then, for a comparison, the rival's claims) that fit in ``room`` characters. src.fact_ids keeps 'approved_facts[i]' (or F<i>) -> the CRM's fact_id."""
    out: list[Any] = []
    ids: dict[str, str] = {}
    used = 2
    for f in src.old.get("approved_facts") or []:
        real, body = str(f.get("fact_id") or f.get("id") or ""), text(f.get("text") or f.get("fact") or f.get("statement"))
        key = f"F{len(out) + 1}" if FACTS_AS_OBJECTS else f"approved_facts[{len(out)}]"
        item: Any = {"id": f"F{len(out) + 1}", "fact": body} if FACTS_AS_OBJECTS else body
        if not real or not body or used + len(json.dumps(item, ensure_ascii=False)) + 2 > room:
            continue
        out.append(item)
        ids[key] = real
        used += len(json.dumps(item, ensure_ascii=False)) + 2
    if is_comparison(src):
        rival = competitor_of(src) or "the competitor"
        for body in rival_blocks(src):
            item = {"id": f"F{len(out) + 1}", "fact": f"{rival}: {body}"} if FACTS_AS_OBJECTS else f"{rival}: {body}"
            if body and used + len(json.dumps(item, ensure_ascii=False)) + 2 <= room:
                out.append(item)
                used += len(json.dumps(item, ensure_ascii=False)) + 2
    src.fact_ids.clear()
    src.fact_ids.update(ids)
    return out


def words_of(src: Source) -> int:
    try:
        n = int(src.brief.get("max_words") or DEFAULT_WORDS)
    except (TypeError, ValueError):
        n = DEFAULT_WORDS
    return max(MIN_WORDS, min(MAX_WORDS, n))


def build_raw(src: Source, room: int) -> dict[str, Any]:
    out: dict[str, Any] = {"channel": src.channel, "channel_type": src.channel_type, "step": "draft", "format": LONG_FORMAT[kind_of(src)], "brief": brief_of(src), "voice": voice_of(src),
                           "voice_style": src.old.get("voice_style") or "beacon", "limits": {"max_words": words_of(src)}, "approved_facts": facts_of(src, room)}
    return {k: v for k, v in out.items() if k in SPEC.keys}


def build_longform(src: Source) -> dict[str, Any]:
    """The workflow's input, facts trimmed to fit. Raises Refused naming a missing field or the size, before any Studio call. A comparison with no competitor named is refused ('needs a person')."""
    if is_comparison(src) and not competitor_of(src):
        raise Refused("Not sent to Studio: needs a person: name the competitor on the comparison piece first. Nothing was spent.")
    out = build_raw(src, BUDGET)
    if size_of(out) > BUDGET:
        out = build_raw(src, max(BUDGET - size_of({**out, "approved_facts": []}), 0))
    if (n := size_of(out)) > BUDGET:
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, Studio's limit is {MAX_CHARS:,}). Nothing was spent.")
    if gone := missing(SPEC, out):
        raise Refused(contract.pre_send_message(contract_of(SPEC), gone))
    return out


def dry_run(src: Source) -> dict[str, Any]:
    """Read only: key names and the character count of each key, the total, what is missing, why it would be refused. No values."""
    try:
        out, problem = build_longform(src), None
    except Refused as why:
        out, problem = build_raw(src, BUDGET), str(why)
    return {"agent": "longform", "keys": {k: len(json.dumps(v, ensure_ascii=False)) for k, v in out.items()}, "total_chars": size_of(out), "limit": MAX_CHARS, "missing": missing(SPEC, out), "refusal": problem}


def read_longform(result: dict[str, Any] | None, status: str | None = None, errors: list[str] | None = None) -> DraftOut | None:
    """The draft: ``title`` and ``body_md`` (as the body). The history text carries the meta title and description, the answer-first line, the word count, how many FAQ and claims, open questions, leftover markers and a cut-off flag. None when there is no body."""
    r = result if isinstance(result, dict) else {}
    body, title = text(r.get("body_md")) or "", text(r.get("title")) or ""
    if not body:
        return None
    markers = sorted({m.group(0) for m in MARKERS.finditer(body)})
    lines = [f"{label}: {v}" for label, v in (("Meta title", text(r.get("meta_title"))), ("Meta description", text(r.get("meta_description"))), ("Answer first", text(r.get("answer_first")))) if v]
    if isinstance(r.get("word_count"), int):
        lines.append(f"Length: {r['word_count']} words")
    for label, key in (("FAQ", "faq"), ("Claims used", "claims_used")):
        if isinstance(r.get(key), list) and r[key]:
            lines.append(f"{label}: {len(r[key])}")
    if questions := [q for q in r.get("open_questions") or [] if isinstance(q, str) and q.strip()]:
        lines.append("Open questions: " + "; ".join(q.strip() for q in questions))
    if markers:
        lines.append("Markers left in the text: " + "; ".join(markers))
    truncated = bool(r.get("truncated"))
    if truncated:
        lines.append("The draft may be cut off.")
    if (status or "").lower() == "partial" and errors:
        lines.append("Studio said: " + "; ".join(errors))
    return DraftOut(title=title or " ".join(body.split()[:10]), body=body, history="\n".join(lines), truncated=truncated, markers_left=markers)


BUILDERS = {"longform": build_longform}
READERS = {"longform": read_longform}
