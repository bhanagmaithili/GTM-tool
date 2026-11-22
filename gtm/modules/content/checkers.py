"""The checkers that exist, said once (Content template > Checker). Pure data, no imports.

Only the long-form checker is built: it is the Studio pipeline's Checker (the answer's check part, and the re-check stage). A "Social checker" is shown greyed "not built yet" on the channel setup and cannot be chosen; "None" means no
checker name goes to the agent and the piece page shows no "Checked by" line (the pipeline's own check part is still in its answer and is not hidden). A saved value that is not in this table (an old "social") counts as none.
"""
from __future__ import annotations

CHECKERS = {"long": "Long-form checker"}
AGENT_LABEL = {"checker": "Long-form checker", "checker-short-formats": "Short-format checker"}  # the step's agent, said by its name: what really runs


def label_of(key: object) -> str | None:
    """The checker's name for a stored Checker choice, or None for none, unset or a checker that does not exist."""
    return CHECKERS.get(str(key or ""))


def label_of_agent(name: object) -> str | None:
    """The checker's name for the Studio agent a channel's check step names (None for an agent that is not a checker)."""
    return AGENT_LABEL.get(str(name or ""))
