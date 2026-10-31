"""A document's charts (spec 33.16): drawn from the before/after's flow object, and each ```mermaid block turned into its picture."""
from __future__ import annotations

import base64
import re
from typing import Any

from gtm.integrations.mermaid_cli import MermaidError, Renderer, render_png

__all__ = ["MermaidError", "Renderer", "charts_from_flow", "render_png", "strip_charts", "with_pictures"]

_BLOCK = re.compile(r"```mermaid[^\n]*\n(.*?)```", re.S | re.I)
STEP_TYPES = (
    ("Beacon executes", "#d1fae5"), ("Beacon + your sign-off", "#dbeafe"), ("Beacon triggers, your system executes", "#ede9fe"),
    ("Already automated today", "#e5e7eb"), ("Customer-owned", "#ffedd5"), ("Needs more detail", "#fee2e2"),
)  # fmt: skip
LEGEND = "<table><tr>" + "".join(f'<td bgcolor="{colour}">{name}</td>' for name, colour in STEP_TYPES) + "</tr></table>"
_TODAY_KEYS = ("today", "before", "current", "as_is")
_WITH_KEYS = ("with_beacon", "after", "future", "to_be")
_LABEL_KEYS = ("label", "step", "name", "title", "text")


def _plain(value: Any) -> str:
    return re.sub(r"[^a-z]+", " ", str(value or "").lower()).strip()


_COLOURS = {_plain(name): (f"t{number}", colour) for number, (name, colour) in enumerate(STEP_TYPES)}


def _label(step: Any) -> str:
    text = step if isinstance(step, str) else next((step[key] for key in _LABEL_KEYS if isinstance(step, dict) and step.get(key)), "")
    return str(text).replace('"', "#quot;").replace("\n", "<br/>").strip()


def _chart(value: Any, *, coloured: bool) -> str | None:
    """Mermaid as it came, or a list of steps. Steps follow one another unless they name a next step or the flow lists edges."""
    if isinstance(value, str):
        found = _BLOCK.search(value)
        code = found.group(1) if found else value
        return code.strip() if code.strip().lower().startswith(("flowchart", "graph")) else None
    edges = value.get("edges") if isinstance(value, dict) else None
    steps = (value.get("steps") or value.get("nodes")) if isinstance(value, dict) else value
    named = [step for step in steps if _label(step)] if isinstance(steps, list) else []
    if not named:
        return None
    nodes = {str(step.get("id")): f"s{number}" for number, step in enumerate(named, 1) if isinstance(step, dict) and step.get("id") is not None}
    lines = ["flowchart TD"]
    used: dict[str, str] = {}
    links: list[str] = []
    for number, step in enumerate(named, 1):
        kind = _COLOURS.get(_plain(step.get("type"))) if coloured and isinstance(step, dict) else None
        lines.append(f'  s{number}["{_label(step)}"]' + (f":::{kind[0]}" if kind else ""))
        if kind:
            used[kind[0]] = kind[1]
        following = step.get("next") if isinstance(step, dict) else None
        targets = following if isinstance(following, list) else [following] if following is not None else []
        links += [f"  s{number} --> {nodes[str(target)]}" for target in targets if str(target) in nodes]
    if isinstance(edges, list):
        links += [f"  {nodes[str(edge.get('from'))]} --> {nodes[str(edge.get('to'))]}" for edge in edges if isinstance(edge, dict) and str(edge.get("from")) in nodes and str(edge.get("to")) in nodes]
    if not links:
        links = [f"  s{number} --> s{number + 1}" for number in range(1, len(named))]
    return "\n".join([*lines, *links, *[f"  classDef {name} fill:{colour},stroke:#6b7280" for name, colour in used.items()]])


def charts_from_flow(flow: Any) -> str | None:
    """The two charts as ```mermaid blocks: "Today", and "With Beacon" coloured by step type. One list of steps draws both."""
    if not isinstance(flow, dict):
        return None
    today = next((flow[key] for key in _TODAY_KEYS if flow.get(key)), None)
    after = next((flow[key] for key in _WITH_KEYS if flow.get(key)), None)
    if today is None and after is None:
        today = after = flow
    sections = [("Today", _chart(today, coloured=False)), ("With Beacon", _chart(after, coloured=True))]
    drawn = [f"## {title}\n\n```mermaid\n{code}\n```" for title, code in sections if code]
    return "\n\n".join(drawn) or None


def strip_charts(markdown_text: str) -> str:
    return _BLOCK.sub("", markdown_text)


async def with_pictures(markdown_text: str, renderer: Renderer) -> tuple[str, list[str]]:
    """Each chart becomes its picture and the colour legend. One that won't draw stays as code, and the AE's told."""
    flags: list[str] = []
    parts: list[str] = []
    last = 0
    for number, found in enumerate(_BLOCK.finditer(markdown_text), start=1):
        parts.append(markdown_text[last : found.start()])
        last = found.end()
        try:
            image = base64.b64encode(await renderer(found.group(1))).decode()
        except MermaidError as error:
            flags.append(f"Chart {number} couldn't be drawn, so it's still code in the doc. {error}")
            parts.append(found.group(0))
            continue
        parts.append(f'\n\n<p><img src="data:image/png;base64,{image}" alt="Chart {number}"></p>\n\n{LEGEND}\n\n')
    parts.append(markdown_text[last:])
    return "".join(parts), flags
