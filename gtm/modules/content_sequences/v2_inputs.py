"""Build each Studio v2 workflow's input from the CRM's own data, instead of the old pipeline Start-step payload (42 keys, 92 000 characters, no ``brief``, refused by Studio as too large). One builder per workflow, each registered by its own module with v2_registry (v2_esk.py, v2_<name>.py); each takes
what the CRM already knows about the run (``Source``) and returns ONLY the keys that workflow lists, measured to stay under Studio's 60 000-character limit. ``approved_facts`` is capped to what fits; site_map, source_library, competitor_*,
registry_overlap and the rest of the old payload go only to a workflow that lists them. A missing required field is named BEFORE any Studio call (the pre-send message), and a payload that is still too large is refused the same way.
Longform, checker and framer-packager are unchanged in the contract: they keep the existing payload. Nothing here sends, writes or spends; ``dry_run`` returns key names and character counts only, never values."""
from __future__ import annotations

import json
import re
from typing import Any

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences import v2_registry
from gtm.modules.content_sequences.v2_results import PLACEHOLDER_WORDS
from gtm.modules.content_sequences.v2_common import (  # noqa: F401  (re-exported: the names callers and tests already use)
    COMPANY_PROFILE, KIND_FORMAT, LIMITS, PREVIEW, SPACE_MISSING, Refused, Source, _brief, _cta, _facts, _fmt, _head, _piece, _signed, _text, _voice, size_of,
)
from gtm.modules.content_sequences.v2_specs import BUDGET, MAX_CHARS, SPECS, Spec, budget_of  # noqa: F401 - BUDGET is re-exported (v2_script reads v2_inputs.BUDGET)


def _build(spec: Spec, src: Source, facts_room: int, build: Any = None) -> dict[str, Any]:
    """The workflow's own builder (registered), reduced to the keys its spec lists."""
    build = build or (wf.build if (wf := v2_registry.get(spec.name)) is not None else None)
    if build is None:
        raise Refused(f"Not sent to Studio: there is no input builder for the agent '{spec.name}' yet, so it cannot run live. Nothing was spent.")
    return {k: v for k, v in build(src, facts_room).items() if k in spec.keys}


def generic_draft(spec: Spec, src: Source) -> dict[str, Any]:
    """The common drafter input (brief, the format's limits, approved facts as F1..Fn, client permissions), finished by the same checks as every v2 input. For a workflow module (v2_script.py) to start from: its facts are trimmed 2 000 characters under the budget so what the module adds (voice, its own limits) still fits."""
    base = {k: v for k, v in {**_head(spec, src), "brief": _brief(src), "limits": dict(LIMITS.get(spec.fmt or "", {})), "approved_facts": [], "client_permissions": src.old.get("client_permissions") or []}.items() if k in spec.keys}
    room = max(budget_of(spec) - 2_000 - size_of(base), 0)
    return _finish(spec, src, {**base, "approved_facts": _facts(src, room)} if "approved_facts" in spec.keys else base)


def shape(name: str | None, src: Source) -> dict[str, Any] | None:
    """The workflow's input, or None when ``name`` is not a v2 workflow with its own builder (the existing payload then goes as it did). Raises ``Refused`` naming the missing field or the size, before any Studio call."""
    chosen = v2_registry.pick(name or "", src)
    if chosen is None or chosen[0].legacy:
        return None
    spec, build = chosen
    return _finish(spec, src, _build(spec, src, budget_of(spec), build))

LINK_PLACEHOLDER_PACKAGERS = ("linkedin-packager", "internal-chat-packager", "brevo-packager")
PLACEHOLDER_TEXT = re.compile(r"\[\s*CTA link\s*\]|\{\{\s*LINK\s*\}\}", re.I)


def _finish(spec: Spec, src: Source, out: dict[str, Any]) -> dict[str, Any]:
    """The checks every v2 input goes through: facts trimmed to fit the budget, too large, and every required path named when missing."""
    limit = budget_of(spec)
    if size_of(out) > limit and "approved_facts" in out:  # shrink the facts to fit, newest first
        fixed = size_of({**out, "approved_facts": []})
        out["approved_facts"] = _facts(src, max(limit - fixed, 0))
        while out["approved_facts"] and size_of(out) > limit:  # belt and braces: whatever the estimate missed, drop the oldest until it fits
            out["approved_facts"].pop()
            src.fact_ids.pop(f"F{len(out['approved_facts']) + 1}", None)
    if (n := size_of(out)) > limit:
        biggest = max(out, key=lambda k: len(json.dumps(out[k], default=str)))
        raise Refused(f"Not sent to Studio: the input is too large ({n:,} characters, budget {limit:,}): {biggest} is the big one. Nothing was spent.")
    if spec.name in LINK_PLACEHOLDER_PACKAGERS and not (out.get("cta") or {}).get("destination_url") and PLACEHOLDER_TEXT.search((out.get("piece") or {}).get("body_md") or ""):
        raise Refused("Not sent to Studio: " + PLACEHOLDER_WORDS + " Nothing was spent.")  # the one place the packager needs a link: Studio would only block it after charging
    if gone := missing(spec, out):
        raise Refused(contract.pre_send_message(_contract(spec), gone))
    return out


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
        out, problem = _build(spec, src, budget_of(spec)), str(why)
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
    v2_registry.load()
    spec = SPECS.get(name)
    if spec is None:  # a named agent with no parity-tested builder never runs Live and never falls back to the old payload
        raise StudioError(f"Not sent to Studio: there is no input builder for the agent '{name}' yet, so it cannot run live. Nothing was spent.")
    if spec.legacy:
        return payload
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415
    from gtm.modules.marketing_plan import channel_template  # noqa: PLC0415

    from gtm.modules.content_sequences import template_inputs  # noqa: PLC0415

    if name == "ai-answer":  # the Beacon pages the answer may link to (up to 40, title and address; the customers the piece must not name stay out), as the drafter contract wants them
        from gtm.modules.content_sequences import internal_links, pipeline  # noqa: PLC0415

        pages = await internal_links.for_brief(session, channel=seq.channel, program=seq.program, hidden=await pipeline.anonymous_names(session, piece), cap=40)
        payload = {**payload, "own_pages": [{"url": p["url"], "title": p["title"], "summary": ""} for p in pages]}
    entry = channel_types.entry_of(seq.channel)
    settings = (await load(session)).event_sweeps or {}
    content = await template_inputs.template_of(session, seq.channel) or {}  # the channel's Content template (Maximum length)
    setup = await agent_binding._setup_of(session, seq)  # noqa: SLF001
    template = channel_template.template_of(setup)  # the channel's saved template: the internal chat space is typed there
    src = Source(channel=str((payload.get("sequence") or {}).get("channel") or seq.channel), channel_type=entry.type if entry else "", step=str(request.get("stage") or "draft"), brief=run.brief if isinstance(run.brief, dict) else {},
                 theme=run.theme, notes=run.notes, kind=piece.kind if piece is not None else seq.piece_kind, old=payload, settings={"what_for": ((setup or {}).get("sections") or {}).get("Identity", {}).get("what_for"), "max_length": content.get("max_length"), "share_space": (PREVIEW.get() or {}).get("space") or (template.internal_chat_space if template else None), "brevo_sender": settings.get("content_brevo_sender"), "brevo_list_ids": settings.get("content_brevo_list_ids")})
    try:
        built = shape(spec.name, src) or payload
    except Refused as why:
        raise StudioError(str(why)) from why
    if src.fact_ids:
        studio.request = {**request, "fact_ids": dict(src.fact_ids)}  # F1..Fn -> the CRM's fact ids, kept on the run
    return built


def is_v2(name: str | None) -> bool:
    """A named workflow whose input is built from its own contract here (not the old pipeline checklist)."""
    v2_registry.load()  # the registered specs are in SPECS from here on
    spec = SPECS.get(name or "")
    return spec is not None and not spec.legacy


PERSON_PATHS = ("brief.", "thread.")  # the fields a PERSON supplies on the slot (everything else is filled or checked when the input is built)
_MISSING = re.compile(r"missing (.+?)\. Nothing was spent")


def sketch_gap(run: Any, name: str, kind: str | None = None, title: str | None = None, channel: str = "") -> str | None:
    """What the slot still lacks that a person must give, before the call is queued, read from the same builder the real call uses: a sketch with the run's channel, a placeholder approved fact (the facts are chosen and checked when the input is built) and the slot's brief.
    Only brief.* / thread.* names are reported; a builder's own plain reason (the thread to paste, no builder registered) is passed on as it is. None when it can go. Read only: nothing is changed."""
    chosen = v2_registry.pick(name, Source(channel=channel, kind=kind))
    spec, build = chosen if chosen is not None else (SPECS[name], None)
    src = Source(channel=channel or "x", brief=run.brief if isinstance(run.brief, dict) else {}, theme=run.theme or title, notes=run.notes, kind=kind,
                 old={"approved_facts": [{"fact_id": "x", "text": "x"}], "client_permissions": []})
    try:
        sketch = _build(spec, src, 100_000, build)
    except Refused as why:
        found = _MISSING.search(str(why))
        if found is None:
            return str(why)  # a plain reason of the builder's own, or "no input builder yet"
        kept = [n for n in found.group(1).split("; ") if n.startswith(PERSON_PATHS)]
        return contract.pre_send_message(_contract(spec), kept) if kept else None  # channel, approved_facts and the like are the builder's to fill and check at send time
    gone = [p for p in missing(spec, sketch) if p.startswith(PERSON_PATHS)]
    return contract.pre_send_message(_contract(spec), gone) if gone else None


def brief_gap(run: Any, name: str, kind: str | None = None, title: str | None = None, channel: str = "") -> str | None:
    """The pre-send gate (``sketch_gap``) for the real path: the run waits with the named fields, like agent_gate.pre_send; nothing is sent."""
    if gap := sketch_gap(run, name, kind, title, channel):
        run.agent_state, run.agent_message = "waiting", gap
        return gap
    return None


def keep_test_tag(run: Any, title: str) -> str:
    """A piece made from a brief whose topic (or the run's theme) is marked TEST keeps its Test tag when the agent's title drops the marker: the tag is the title's own pattern (content.queues.is_test_title), so it is put back as "[TEST] ..."."""
    from gtm.modules.content import queues  # noqa: PLC0415 - the content package imports content_sequences

    brief = run.brief if isinstance(run.brief, dict) else {}
    marked = queues.is_test_title(str(brief.get("topic") or "")) or queues.is_test_title(run.theme or "")
    return f"[TEST] {title}" if marked and not queues.is_test_title(title) else title



def keep_from_answer(run: Any, studio: Any, parsed: Any) -> None:
    """What a v2 answer leaves on the run: the Email Drafter's subject, preheader and call to action (run.brief["email"], read later by the Brevo packager) and the CRM fact ids its claims_used named (F1..Fn mapped back through the
    ids kept when the input was built), for ``land`` to put on the piece. Only words and ids; nothing else changes."""
    if not isinstance(parsed, dict):
        return
    if isinstance(parsed.get("email_parts"), dict):
        run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), "email": parsed["email_parts"]}
    sent = (studio.request or {}).get("fact_ids") or {}
    if used := [sent[f] for f in parsed.get("claim_sources") or [] if f in sent]:
        studio.request = {**(studio.request or {}), "claim_fact_ids": used}


def land(run: Any, studio: Any, piece: Any, title: str) -> str:
    """The piece's title (with its Test tag kept) and, when the draft named the approved facts it used, those facts on the piece (piece.fact_ids), so "an approved fact" counts as its source."""
    used = (studio.request or {}).get("claim_fact_ids") or []
    if used:
        piece.fact_ids = list(dict.fromkeys([*(piece.fact_ids or []), *used]))
    return keep_test_tag(run, title)


async def check_gap(session: Any, seq: Any, run: Any, held: Any = None) -> str | None:
    """Before a paid draft: what the channel's CHECK step will need from the slot brief that is not there yet (its reader, angle and proof points), so nobody pays for a draft that can never be checked. Only when the template's Check step is bound to a real checker
    (not the test agent). The run waits with the named fields, like the draft's own gate. None when the check can run, or the channel has no real check."""
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415

    bound = await agent_binding.for_stage(session, seq, run, "recheck")
    if bound is None or bound.refusal or bound.stub:
        return None
    src = Source(channel=seq.channel, kind=seq.piece_kind, brief=run.brief if isinstance(run.brief, dict) else {}, theme=run.theme or (held.title if held is not None else None), notes=run.notes)
    chosen = v2_registry.pick(bound.name, src)
    if chosen is None:
        return None
    spec, _build = chosen
    gone = [p for p in contract.missing_input(_contract(spec), {"brief": _brief(src), "thread": {"title": "x", "body": "x"}}) if p.startswith("brief.")]
    if not gone:
        return None
    run.agent_state = "waiting"
    run.agent_message = f"Not started: the check after the draft needs {', '.join(gone)} on the slot brief, and a draft that could never be checked is not paid for. Add it and save the brief again. Nothing was spent."
    return run.agent_message
