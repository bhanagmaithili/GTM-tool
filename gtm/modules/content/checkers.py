"""The checkers that exist, said once (Content template > Checker). Pure data, no imports.

Only the long-form checker is built: it is the Studio pipeline's Checker (the answer's check part, and the re-check stage). A "Social checker" is shown greyed "not built yet" on the channel setup and cannot be chosen; "None" means no
checker name goes to the agent and the piece page shows no "Checked by" line (the pipeline's own check part is still in its answer and is not hidden). A saved value that is not in this table (an old "social") counts as none.
"""
from __future__ import annotations

CHECKERS = {"long": "Long-form checker"}


def label_of(key: object) -> str | None:
    """The checker's name for a stored Checker choice, or None for none, unset or a checker that does not exist."""
    return CHECKERS.get(str(key or ""))
