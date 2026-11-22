"""Shared by every v2 workflow module (v2_esk.py and the other channels' v2_<name>.py): what the CRM knows about one run (``Source``), the small readers of it (brief, facts as F1..Fn, voice, signature, piece, call to action), the
refusal type and the sender's own size count. A workflow module imports from here, never from v2_inputs (which dispatches to the registry, v2_registry.py)."""
from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from gtm.modules.content_sequences.v2_specs import Spec

LIMITS = {"social": {"max_chars": 1300, "variants": 1}, "email": {"max_words": 400}, "community": {"max_words": 220}, "script": {"max_seconds": 120}, "research": {"max_keywords": 20, "max_sources": 8}}
KIND_FORMAT = {"post": "social", "share_kit": "social", "founder_post": "social", "newsletter": "email", "video": "script", "message": "community"}  # the kinds the short checker knows: ANY other kind has no format (format_of is None, _fmt refuses): never "social" by default
ANSWER_FORMAT = "community"  # the short checker's format word for an AI answer: ONE constant. The live checker accepts only social, community, email and script and REFUSES "answer" (Marketing agent, 23 Nov): it holds the answer to max_words 600 (up to 720 with its 20% leeway) under community's tone rules, which are untested on an answer (a known risk)
ANSWER_LIMITS = {"min_words": 150, "max_words": 600}  # an AI answer's length: the drafter gets both (v2_ai_answer); the checker gets only max_words (ANSWER_CHECK_LIMITS): community has no minimum
ANSWER_CHECK_LIMITS = {"max_words": ANSWER_LIMITS["max_words"]}
ANSWER_ALLOW_LINKS = True  # the community checker refuses links unless told they are allowed, and an AI answer links to Beacon's own pages
NO_FORMAT = "No checker format for this kind of piece ({kind}). A person checks it. Nothing was spent."
SPACE_MISSING = "Not sent to Studio: set Internal chat space (name only) on the channel first. Nothing was spent."  # NO default space: a person types it on the channel (template field internal_chat_space)
COMPANY_PROFILE = {"id": "beacon-company-page", "name": "Beacon", "type": "company"}


@dataclass
class Source:
    """What the CRM knows about one run, read once by agent.build (or a fixture in a test)."""
    channel: str
    channel_type: str = ""
    step: str = "draft"
    brief: dict[str, Any] = field(default_factory=dict)  # the slot's brief as stored: topic, reader, angle, cta, proof_points (plus keys that are never sent)
    theme: str | None = None
    notes: str | None = None
    kind: str | None = None  # the piece kind
    old: dict[str, Any] = field(default_factory=dict)  # the existing pipeline payload (approved_facts, client_permissions, source_library, voice_style, author_voice, byline, piece, approver, approved_at, cta, motion ...)
    settings: dict[str, Any] = field(default_factory=dict)  # the packagers' own inputs: share_space (the channel template's Internal chat space), brevo sender and lists (Marketing settings)
    fact_ids: dict[str, str] = field(default_factory=dict)  # filled by the builder: the id Studio sees (F1..Fn) -> the CRM's fact_id, so claims_used[].source can be linked back


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _brief(src: Source) -> dict[str, Any]:
    raw = src.brief
    cta = raw.get("call_to_action") or raw.get("cta")
    out = {"topic": _text(raw.get("topic")) or _text(src.theme), "reader": _text(raw.get("reader")), "angle": _text(raw.get("angle")), "call_to_action": _text(cta), "proof_points": [p for p in raw.get("proof_text") or raw.get("proof_points") or [] if _text(p)]}  # claim text the owner typed wins over the older labels (H6)
    return {k: v for k, v in out.items() if v}  # notes, timing, by_hand, planned_on, keyword_source and hand_keywords are the CRM's own and never go


def _facts(src: Source, room: int) -> list[dict[str, str]]:
    """[{id: F1.., fact}] newest first, as many as fit in ``room`` characters; ``src.fact_ids`` keeps F1.. -> the CRM's fact_id (Studio's claims_used[].source names the F id)."""
    out, used, ids = [], 2, {}
    for f in src.old.get("approved_facts") or []:
        real = str(f.get("fact_id") or f.get("id") or "")
        text = str(f.get("text") or f.get("fact") or f.get("statement") or "")
        item = {"id": f"F{len(out) + 1}", "fact": text}
        size = len(json.dumps(item, default=str)) + 2  # the sender's own serialisation (non-ASCII counts as \\uXXXX) plus the ", " between items
        if not real or not text or used + size > room:
            continue
        out.append(item)
        ids[item["id"]] = real
        used += size
    src.fact_ids.clear()
    src.fact_ids.update(ids)
    return out


def _voice(src: Source) -> dict[str, Any] | None:
    """The author's own recorded samples, text only, and their name when the byline is a person; nothing at all when no samples are recorded (no invented author, no placeholder voice)."""
    voice = src.old.get("author_voice") or {}
    samples = [s["text"] if isinstance(s, dict) else str(s) for s in voice.get("samples") or [] if (s.get("text") if isinstance(s, dict) else s)]
    author = _text((src.old.get("byline") or {}).get("name"))
    return {k: v for k, v in {"author": author, "samples": samples[:3]}.items() if v} if samples else None


def _signed(src: Source) -> dict[str, Any]:
    old = src.old
    return {"approver": old.get("approver") or {}, "approved_at": old.get("approved_at"), "utm_rules": {"motion": _text(old.get("sales_motion")) or _text(old.get("motion"))}}


def _piece(src: Source) -> dict[str, Any]:
    p = src.old.get("piece") or {}
    return {"title": _text(p.get("title")), "body_md": _text(p.get("body") or p.get("body_md"))}


def _cta(src: Source) -> dict[str, Any] | None:
    url = _text((src.old.get("cta") or {}).get("destination_url"))
    return {"destination_url": url} if url else None


def is_answer(src: Source) -> bool:
    """An AI answers piece: its channel type says so (the run), else its channel's registry type (a read made before the run has a type)."""
    from gtm.modules.marketing_plan import channel_types  # noqa: PLC0415

    entry = channel_types.entry_of(src.channel)
    return src.channel_type == "ai_answers" or (not src.channel_type and entry is not None and entry.type == "ai_answers")


def format_of(src: Source) -> str | None:
    """The short formats' word for this piece: an AI answer, a community channel, or a kind in KIND_FORMAT; None for any other kind (never a guess)."""
    if is_answer(src):
        return ANSWER_FORMAT
    if "community" in src.channel.lower() or "reddit" in src.channel.lower():
        return "community"
    return KIND_FORMAT.get(src.kind or "")


def _fmt(src: Source) -> str:
    """``format_of``, or a plain refusal BEFORE any call for a kind that has no short-format checker (it was 'social' for every unknown kind: a 2 600 character answer failed as a 1 300 character post)."""
    word = format_of(src)
    if word is None:
        raise Refused(NO_FORMAT.format(kind=src.kind or "no kind"))
    return word


def _max_chars(src: Source, default: int) -> int:
    """The channel's Content template "Maximum length (characters)" when it is a number the contract accepts (200 to 3 000), else the default: the drafter's max_chars and the checker's limit come from the same place."""
    value = src.settings.get("max_length")
    return value if isinstance(value, int) and not isinstance(value, bool) and 200 <= value <= 3000 else default


def _head(spec: Spec, src: Source) -> dict[str, Any]:
    return {"channel": src.channel, "channel_type": src.channel_type, "step": src.step, "format": spec.fmt or _fmt(src)}




PREVIEW: ContextVar[dict[str, Any] | None] = ContextVar("v2_preview", default=None)  # set only by the read-only dry run (gtm.tools.v2_dry_run): in-memory overrides, e.g. {"space": "Employee advocacy"}; never stored


def size_of(payload: dict[str, Any]) -> int:
    """Characters as the sender counts them: json.dumps(flattened payload, default=str), the text Studio's input check measures."""
    return len(json.dumps(payload, default=str))




class Refused(Exception):
    """A v2 call that must not be sent; the message is the plain pre-send reason."""
