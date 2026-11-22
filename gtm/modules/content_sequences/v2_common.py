"""Shared by every v2 workflow module (v2_esk.py and the other channels' v2_<name>.py): what the CRM knows about one run (``Source``), the small readers of it (brief, facts as F1..Fn, voice, signature, piece, call to action), the
refusal type and the sender's own size count. A workflow module imports from here, never from v2_inputs (which dispatches to the registry, v2_registry.py)."""
from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from gtm.modules.content_sequences.v2_specs import Spec

LIMITS = {"social": {"max_chars": 1300, "variants": 1}, "email": {"max_words": 400}, "community": {"max_words": 220}, "script": {"max_seconds": 120}, "research": {"max_keywords": 20, "max_sources": 8}}
KIND_FORMAT = {"post": "social", "share_kit": "social", "founder_post": "social", "newsletter": "email", "video": "script", "message": "community"}
CTA_LINK_MISSING = "Not sent to Studio: set the call-to-action link for this channel first. Nothing was spent."  # a packager with call-to-action words but no address is blocked by Studio: refused here instead of paying for it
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


def _fmt(src: Source) -> str:
    if "community" in src.channel.lower() or "reddit" in src.channel.lower():
        return "community"
    return KIND_FORMAT.get(src.kind or "", "social")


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
