"""Build each Studio v2 workflow's input from the CRM's own data, instead of the old pipeline Start-step payload (42 keys, 92 000 characters, no ``brief``, refused by Studio as too large). One builder per workflow (v2_specs.SPECS); each takes
what the CRM already knows about the run (``Source``) and returns ONLY the keys that workflow lists, measured to stay under Studio's 60 000-character limit. ``approved_facts`` is capped to what fits; site_map, source_library, competitor_*,
registry_overlap and the rest of the old payload go only to a workflow that lists them. A missing required field is named BEFORE any Studio call (the pre-send message), and a payload that is still too large is refused the same way.
Longform, checker and framer-packager are unchanged in the contract: they keep the existing payload. Nothing here sends, writes or spends; ``dry_run`` returns key names and character counts only, never values."""
from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences.v2_specs import BUDGET, MAX_CHARS, SPECS, Spec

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
    out = {"topic": _text(raw.get("topic")) or _text(src.theme), "reader": _text(raw.get("reader")), "angle": _text(raw.get("angle")), "call_to_action": _text(cta), "proof_points": [p for p in raw.get("proof_points") or [] if _text(p)]}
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


def _head(spec: Spec, src: Source) -> dict[str, Any]:
    return {"channel": src.channel, "channel_type": src.channel_type, "step": src.step, "format": spec.fmt or _fmt(src)}


def _build(spec: Spec, src: Source, facts_room: int) -> dict[str, Any]:
    out = _head(spec, src)
    name = spec.name
    if name in ("social-drafter", "email-drafter", "script-drafter"):
        out.update(brief=_brief(src), limits=dict(LIMITS[out["format"]]), approved_facts=_facts(src, facts_room), client_permissions=src.old.get("client_permissions") or [])
        if name == "social-drafter":
            out["voice_style"] = src.old.get("voice_style") or "beacon"
            if voice := _voice(src):
                out["voice"] = voice
    elif name == "community-answer":
        thread = src.brief.get("thread") if isinstance(src.brief.get("thread"), dict) else {"title": _text(src.brief.get("topic")) or _text(src.theme), "body": _text(src.notes)}
        out.update(thread={k: v for k, v in thread.items() if v}, allow_links=False, limits=dict(LIMITS["community"]), approved_facts=_facts(src, facts_room), client_permissions=src.old.get("client_permissions") or [])
    elif name == "research":
        lib = [{"title": s.get("title"), "url": s.get("url"), "summary": s.get("summary")} for s in src.old.get("source_library") or [] if s.get("url")]
        out.update(brief={k: v for k, v in _brief(src).items() if k in ("topic", "reader")}, source_library=lib[:20], seed_urls=[s["url"] for s in lib[:3]], limits=dict(LIMITS["research"]))
    elif name == "checker-short-formats":
        out.update(piece={k: v for k, v in _piece(src).items() if v}, brief=_brief(src), approved_facts=_facts(src, facts_room), limits={k: v for k, v in LIMITS[out["format"]].items() if k != "variants"})  # the same cap the drafter was held to (social 1300): without it the check defaults to 3000 and an over-long post passes
    else:  # the three packagers
        out.update(piece=_piece(src), **_signed(src))
        if cta := _cta(src):
            out["cta"] = cta
        if name == "linkedin-packager":
            byline = src.old.get("byline") or {}
            out["profile"] = COMPANY_PROFILE if byline.get("kind") == "company" else ({"id": (_text(byline.get("name")) or "").lower().replace(" ", "-"), "name": _text(byline.get("name")), "type": "person"} if _text(byline.get("name")) else {})
        elif name == "internal-chat-packager":
            out["space"] = {"name": _text(src.settings.get("share_space"))} if _text(src.settings.get("share_space")) else {}
        else:
            out.update(email={"subject": _text(src.brief.get("subject")) or _piece(src)["title"], "preheader": _text(src.brief.get("preheader"))}, sender=src.settings.get("brevo_sender") or {})
            if ids := src.settings.get("brevo_list_ids"):
                out["list_ids"] = ids
    return {k: v for k, v in out.items() if k in spec.keys}


PREVIEW: ContextVar[dict[str, Any] | None] = ContextVar("v2_preview", default=None)  # set only by the read-only dry run (gtm.tools.v2_dry_run): in-memory overrides, e.g. {"space": "Employee advocacy"}; never stored


def size_of(payload: dict[str, Any]) -> int:
    """Characters as the sender counts them: json.dumps(flattened payload, default=str), the text Studio's input check measures."""
    return len(json.dumps(payload, default=str))


def shape(name: str | None, src: Source) -> dict[str, Any] | None:
    """The workflow's input, or None when ``name`` is not a v2 workflow with its own builder (the existing payload then goes as it did). Raises ``Refused`` naming the missing field or the size, before any Studio call."""
    spec = SPECS.get(name or "")
    if spec is None or spec.legacy:
        return None
    out = _build(spec, src, BUDGET)
    if size_of(out) > BUDGET and "approved_facts" in out:  # shrink the facts to fit, newest first
        fixed = size_of({**out, "approved_facts": []})
        out["approved_facts"] = _facts(src, max(BUDGET - fixed, 0))
        while out["approved_facts"] and size_of(out) > BUDGET:  # belt and braces: whatever the estimate missed, drop the oldest until it fits
            out["approved_facts"].pop()
            src.fact_ids.pop(f"F{len(out['approved_facts']) + 1}", None)
    if (n := size_of(out)) > BUDGET:
        biggest = max(out, key=lambda k: len(json.dumps(out[k], default=str)))
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, budget {BUDGET:,}): {biggest} is the big one. Nothing was spent.")
    if spec.name == "internal-chat-packager" and not (out.get("space") or {}).get("name"):
        raise Refused(SPACE_MISSING)
    if spec.name.endswith("-packager") and not spec.legacy and not (out.get("cta") or {}).get("destination_url") and (_text((src.old.get("cta") or {}).get("text")) or _brief(src).get("call_to_action")):
        raise Refused(CTA_LINK_MISSING)  # the piece or its brief has call-to-action words, but no destination (the piece's own link, or the channel's Content template call-to-action link)
    if gone := missing(spec, out):
        raise Refused(contract.pre_send_message(_contract(spec), gone))
    return out


class Refused(Exception):
    """A v2 call that must not be sent; the message is the plain pre-send reason."""


def _contract(spec: Spec) -> contract.Contract:
    return contract.Contract(action="v2", channel_type=spec.name, required=spec.required, any_of=(), needs_title=False, min_chars=0, max_chars=0)


def missing(spec: Spec, payload: dict[str, Any]) -> list[str]:
    return contract.missing_input(_contract(spec), payload)


def dry_run(name: str, src: Source) -> dict[str, Any]:
    """Read only, for confirming a piece before any call: the key names and the character count of each key, the total, and what is missing. No values."""
    spec = SPECS[name]
    try:
        out = shape(name, src) or {}
        problem = None
    except Refused as why:
        out, problem = _build(spec, src, BUDGET), str(why)
    return {"agent": name, "keys": {k: len(json.dumps(v, ensure_ascii=False)) for k, v in out.items()}, "total_chars": size_of(out), "limit": MAX_CHARS, "missing": missing(spec, out), "refusal": problem, "legacy": spec.legacy}


async def apply(session: Any, studio: Any, run: Any, seq: Any, piece: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Called by agent.build once the existing payload is assembled: for a NAMED v2 workflow, the input built from its contract replaces it (StudioError, naming the field, when it cannot be built); any other call keeps ``payload``."""
    from gtm.integrations.studio import StudioError  # noqa: PLC0415 - kept out of module load
    from gtm.modules.marketing_plan import channel_types  # noqa: PLC0415
    from gtm.modules.sourcing.settings import load  # noqa: PLC0415

    request = studio.request or {}
    name = str(request.get("studio_agent") or "")
    if not name or name == "stub (test)" or request.get("agent") != "pipeline":  # the in-CRM stub answers locally and needs no input
        return payload
    spec = SPECS.get(name)
    if spec is None:  # a named agent with no parity-tested builder never runs Live and never falls back to the old payload
        raise StudioError(f"Not sent to Studio: there is no input builder for the agent '{name}' yet, so it cannot run live. Nothing was spent.")
    if spec.legacy:
        return payload
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415
    from gtm.modules.marketing_plan import channel_template  # noqa: PLC0415

    entry = channel_types.entry_of(seq.channel)
    settings = (await load(session)).event_sweeps or {}
    template = channel_template.template_of(await agent_binding._setup_of(session, seq))  # noqa: SLF001 - the channel's saved template: the internal chat space is typed there
    src = Source(channel=str((payload.get("sequence") or {}).get("channel") or seq.channel), channel_type=entry.type if entry else "", step=str(request.get("stage") or "draft"), brief=run.brief if isinstance(run.brief, dict) else {},
                 theme=run.theme, notes=run.notes, kind=piece.kind if piece is not None else seq.piece_kind, old=payload, settings={"share_space": (PREVIEW.get() or {}).get("space") or (template.internal_chat_space if template else None), "brevo_sender": settings.get("content_brevo_sender"), "brevo_list_ids": settings.get("content_brevo_list_ids")})
    try:
        built = shape(spec.name, src) or payload
    except Refused as why:
        raise StudioError(str(why)) from why
    if src.fact_ids:
        studio.request = {**request, "fact_ids": dict(src.fact_ids)}  # F1..Fn -> the CRM's fact ids, kept on the run
    return built


def is_v2(name: str | None) -> bool:
    """A named workflow whose input is built from its own contract here (not the old pipeline checklist)."""
    spec = SPECS.get(name or "")
    return spec is not None and not spec.legacy


def brief_gap(run: Any, name: str, kind: str | None = None, title: str | None = None) -> str | None:
    """The pre-send gate for a v2 workflow, before the call is queued: what its contract needs that the slot's brief does not have yet (the facts are checked when the input is built). None when it can go. Nothing is spent."""
    spec = SPECS[name]
    src = Source(channel="", brief=run.brief if isinstance(run.brief, dict) else {}, theme=run.theme or title, notes=run.notes, kind=kind)
    sketch = _build(spec, src, 0)
    gone = [p for p in missing(spec, sketch) if p.startswith(("brief.", "thread."))]
    if not gone:
        return None
    run.agent_state, run.agent_message = "waiting", contract.pre_send_message(_contract(spec), gone)  # the run waits with the named fields, like agent_gate.pre_send; nothing is sent
    return run.agent_message


def keep_test_tag(run: Any, title: str) -> str:
    """A piece made from a brief whose topic (or the run's theme) is marked TEST keeps its Test tag when the agent's title drops the marker: the tag is the title's own pattern (content.queues.is_test_title), so it is put back as "[TEST] ..."."""
    from gtm.modules.content import queues  # noqa: PLC0415 - the content package imports content_sequences

    brief = run.brief if isinstance(run.brief, dict) else {}
    marked = queues.is_test_title(str(brief.get("topic") or "")) or queues.is_test_title(run.theme or "")
    return f"[TEST] {title}" if marked and not queues.is_test_title(title) else title
