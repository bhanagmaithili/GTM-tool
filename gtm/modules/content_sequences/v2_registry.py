"""The hook every v2 workflow plugs into. A workflow module (v2_esk.py for the Employee share kit's three; v2_<name>.py for each other channel's) calls ``register(name, build, read, spec)`` once, at import, and is listed in ``load()`` below with ONE import line.

  * ``build(src, facts_room) -> dict``  the workflow's input from what the CRM knows (``v2_common.Source``): only that workflow's keys; it may raise ``v2_common.Refused`` with a named reason. ``facts_room`` is how many characters of approved facts fit.
  * ``read(parsed, result, out) -> dict``  the answer's ``result`` read into the CRM's own answer shape (``out`` is the answer so far): add ``draft``/``check``/``package``/status keys and return it, or return ``out`` unchanged when the result is not that workflow's.
    Called by agent_contract.normalise (through v2_wire.lift) for every v2 answer, so a reader must only act on its own workflow's result keys.
  * ``spec``  v2_specs.Spec: format, the dotted paths that must be non-empty before a call, the top-level keys it may carry.

v2_inputs / v2_specs / v2_wire dispatch through this registry. A named agent with no registered workflow keeps refusing Live with the named reason (v2_inputs.apply); longform, checker and framer-packager stay on the existing payload (legacy specs)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from gtm.modules.content_sequences.v2_specs import SPECS, Spec

Build = Callable[[Any, int], dict[str, Any]]
Read = Callable[[dict[str, Any], dict[str, Any], dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class Workflow:
    spec: Spec
    build: Build | None
    read: Read | None


WORKFLOWS: dict[str, Workflow] = {}
VARIANTS: dict[tuple[str, str], tuple[Spec, Build]] = {}  # (agent name, format) -> the spec and builder for that format (e.g. checker-short-formats for a community answer needs fewer brief fields)


def register(name: str, build: Build | None, read: Read | None, spec: Spec) -> None:
    """Add a workflow. ``name`` is the Studio agent (the slot marketing.agent.<name>) and must be the spec's name; registering it again replaces it (a hand's module owns its name)."""
    if spec.name != name:
        raise ValueError(f"the spec is for {spec.name!r}, not {name!r}")
    WORKFLOWS[name] = Workflow(spec, build, read)
    SPECS[name] = spec


def register_variant(name: str, fmt: str, build: Build, spec: Spec) -> None:
    """The same agent with another contract for one format: ``pick`` chooses it when the run's format is ``fmt``."""
    VARIANTS[(name, fmt)] = (spec, build)


def pick(name: str, src: Any) -> tuple[Spec, Build | None] | None:
    """The spec and builder to use for this agent and this run: the variant for the run's format when one is registered, else the workflow's own. None when the agent has no spec at all."""
    from gtm.modules.content_sequences.v2_common import format_of, is_answer  # noqa: PLC0415

    load()
    key = "answer" if is_answer(src) else format_of(src) or ""  # an AI answer is checked as a community format but never by the community variant (its limits and brief are a thread's)
    if (variant := VARIANTS.get((name, key))) is not None:
        return variant
    wf = WORKFLOWS.get(name)
    spec = wf.spec if wf is not None else SPECS.get(name)
    return (spec, wf.build if wf is not None else None) if spec is not None else None


def get(name: str | None) -> Workflow | None:
    load()
    return WORKFLOWS.get(name or "")


def readers() -> list[Read]:
    """Every distinct reader, in registration order (a module may register one reader for several workflows)."""
    load()
    seen: list[Read] = []
    for wf in WORKFLOWS.values():
        if wf.read is not None and wf.read not in seen:
            seen.append(wf.read)
    return seen


_loaded = False


def load() -> None:
    """Import every workflow module once. ONE line per module: a hand's module is added here when it is wired in."""
    global _loaded  # noqa: PLW0603
    if _loaded:
        return
    _loaded = True
    from gtm.modules.content_sequences import v2_esk  # noqa: F401, PLC0415  Employee share kit: social-drafter, checker-short-formats, internal-chat-packager
    from gtm.modules.content_sequences import v2_research  # noqa: F401, PLC0415  research (Plan keyword set, themes, sources)
    from gtm.modules.content_sequences import v2_hands  # noqa: F401, PLC0415  linkedin-packager, community-answer (+ its checker), script-drafter
