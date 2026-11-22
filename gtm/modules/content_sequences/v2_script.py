"""The Script Drafter (Studio v2 workflow ``script-drafter``): YouTube and Prebuilt demo videos. Hand H4. Two PURE functions the registry plugs in with one line, plus the plain texts around them. Nothing here sends, writes, spends or touches a template.

* ``build(src)``  the input for the workflow, from the CRM's own data: ``format script``, ``brief{topic, reader, angle, call_to_action, proof_points}``, ``limits{max_seconds}`` (default 120, Studio accepts 20 to 600), ``approved_facts [{id, fact}]``, ``client_permissions``,
  and the author's own recorded voice samples when there are any. Same gates and size budget as every v2 builder (it calls ``v2_inputs.shape``); a missing brief field or a payload that is too large raises ``v2_inputs.Refused`` BEFORE any call.
* ``read(result)``  the answer's ``result`` (``title, hook, scenes[{n, spoken, on_screen, visual_note, seconds}], cta, total_seconds, spoken_word_count, claims_used, open_questions, markers_left, truncated``) as the CRM's draft: the piece body is the script
  laid out scene by scene, the history carries claims used, open questions, a length warning when the script runs over the limit, and leftover markers. ``None`` when the answer has no scene with spoken text (the caller says "Studio sent back no script"). The return type is
  ``v2_results.DraftOut``, so ``v2_wire.lift`` takes it in unchanged.
"""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_inputs
from gtm.modules.content_sequences.v2_results import DraftOut
from gtm.modules.content_sequences.v2_specs import SPECS

NAME = "script-drafter"
SPEC = SPECS[NAME]
DEFAULT_SECONDS, MIN_SECONDS, MAX_SECONDS = 120, 20, 600  # the contract: limits.max_seconds default 120 (20 to 600)
NO_SCRIPT = "Studio sent back no script (no scene with spoken text)."
BAD_SECONDS = "Not sent to Studio: the video length must be between {lo} and {hi} seconds (got {got}). Nothing was spent."


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def max_seconds_of(src: v2_inputs.Source) -> int:
    """The length limit for this run: ``src.settings['max_seconds']`` (a channel setting, when one exists), else 120. Raises Refused outside 20 to 600 so a bad setting never reaches Studio."""
    raw = src.settings.get("max_seconds")
    if raw in (None, ""):
        return DEFAULT_SECONDS
    try:
        seconds = int(raw)
    except (TypeError, ValueError):
        seconds = -1
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise v2_inputs.Refused(BAD_SECONDS.format(lo=MIN_SECONDS, hi=MAX_SECONDS, got=raw))
    return seconds


def _voice(src: v2_inputs.Source) -> dict[str, Any] | None:
    """The author's recorded samples (text only), with a name only when the byline is a person. No samples: no voice key at all (nothing invented)."""
    voice = src.old.get("author_voice") or {}
    samples = [s["text"] if isinstance(s, dict) else str(s) for s in voice.get("samples") or [] if (s.get("text") if isinstance(s, dict) else s)]
    author = _text((src.old.get("byline") or {}).get("name"))
    return {k: v for k, v in {"author": author, "samples": samples[:3]}.items() if v} if samples else None


def build(src: v2_inputs.Source) -> dict[str, Any]:
    """The Script Drafter's input (crm_run_id is added by the sender). Raises ``v2_inputs.Refused`` naming the missing field or the size."""
    seconds = max_seconds_of(src)  # checked first: a bad length is refused whatever else is missing
    out = v2_inputs.shape(NAME, src)
    if out is None:  # not reachable while the spec is not legacy; kept so a registry change fails loudly
        raise v2_inputs.Refused("Not sent to Studio: the script drafter has no input builder. Nothing was spent.")
    out["format"], out["limits"] = "script", {"max_seconds": seconds}
    if voice := _voice(src):
        out["voice"] = voice
    out.pop("voice_style", None)  # the script contract has no voice_style (that is the social drafter's)
    if (n := v2_inputs.size_of(out)) > v2_inputs.BUDGET:
        raise v2_inputs.Refused(f"Not sent to Studio: the input is too large ({n:,} characters, Studio's limit is {v2_inputs.MAX_CHARS:,}). Nothing was spent.")
    return out


def _scenes(result: dict[str, Any]) -> list[dict[str, Any]]:
    raw = result.get("scenes")
    return [s for s in raw if isinstance(s, dict) and _text(s.get("spoken"))] if isinstance(raw, list) else []


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _lines(items: Any, keys: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        line = _text(item) if isinstance(item, str) else next((_text(item[k]) for k in keys if isinstance(item, dict) and _text(item.get(k))), "")
        if line:
            out.append(line)
    return out


def _body(title: str, hook: str, scenes: list[dict[str, Any]], cta: str, total: int | None) -> str:
    parts = [f"# {title}"] if title else []
    if hook:
        parts.append(f"**Hook:** {hook}")
    for n, scene in enumerate(scenes, start=1):
        sec = _number(scene.get("seconds"))
        block = [f"**Scene {_number(scene.get('n')) or n}**" + (f" ({sec} s)" if sec is not None else ""), f"Spoken: {_text(scene.get('spoken'))}"]
        if _text(scene.get("on_screen")):
            block.append(f"On screen: {_text(scene.get('on_screen'))}")
        if _text(scene.get("visual_note")):
            block.append(f"Visual: {_text(scene.get('visual_note'))}")
        parts.append("\n".join(block))
    if cta:
        parts.append(f"**Call to action:** {cta}")
    if total is not None:
        parts.append(f"Total: about {total} seconds")
    return "\n\n".join(parts)


def read(result: dict[str, Any] | None, topic: str | None = None, max_seconds: int = DEFAULT_SECONDS) -> DraftOut | None:
    """The CRM's draft from a Script Drafter ``result``, or None when no scene has spoken text. The title is the answer's title, else its hook, else the topic. A script over ``max_seconds`` or a total that does not match its scenes is a WARNING in the history
    (the checker decides), never a refusal; a cut-off answer sets ``truncated``."""
    r = result if isinstance(result, dict) else {}
    scenes = _scenes(r)
    if not scenes:
        return None
    hook, cta = _text(r.get("hook")), _text(r.get("cta"))
    title = _text(r.get("title")) or hook or _text(topic)
    summed = sum(_number(s.get("seconds")) or 0 for s in scenes)
    total = _number(r.get("total_seconds"))
    if total is None and summed:
        total = summed
    spoken = " ".join(_text(s.get("spoken")) for s in scenes)
    words = _number(r.get("spoken_word_count"))
    markers = r.get("markers_left")
    marker_lines = _lines(markers, ("reason", "text", "message")) if isinstance(markers, list) else (["Placeholders are still in the script"] if markers is True else [])
    truncated = bool(r.get("truncated"))
    lines = [f"Length: {total if total is not None else '?'} seconds, {words if words is not None else len(spoken.split())} spoken words, {len(scenes)} scenes"]
    if total is not None and total > max_seconds:
        lines.append(f"Warning: the script runs {total - max_seconds} seconds over the {max_seconds} second limit.")
    if total is not None and summed and summed != total:
        lines.append(f"Warning: the scene times add up to {summed} seconds but the total says {total}.")
    if claims := _lines(r.get("claims_used"), ("claim", "text")):
        lines.append("Claims used: " + "; ".join(claims))
    if questions := _lines(r.get("open_questions"), ("question", "text", "message")):
        lines.append("Open questions: " + "; ".join(questions))
    if marker_lines:
        lines.append("Markers left in the script: " + "; ".join(marker_lines))
    if truncated:
        lines.append("The script may be cut off.")
    return DraftOut(title=title, body=_body(_text(r.get("title")) or title, hook, scenes, cta, total), history="\n".join(lines), variants=[], truncated=truncated, markers_left=marker_lines)


def spoken_text(result: dict[str, Any] | None) -> str:
    """Only what is said aloud, scene by scene (for a length check by a person or the short-formats checker)."""
    return "\n".join(_text(s.get("spoken")) for s in _scenes(result if isinstance(result, dict) else {}))
