"""The ONE wording and the ONE count of the Checker, for every screen: My day's reasons, Review & send's rows, the piece's Checker block, its History line.

The count is the Checker's own per-check answer (``check_rows.rows``): how many of its checks failed (or, for a flag, were warned), out of all it ran. The same sentences are in the frontend's
``checkerWords.ts`` (one formatter), and both are tested on the same cases. Pure; nothing is read or written.
"""
from __future__ import annotations

from typing import Any

NOT_RUN = "Checker: not run yet"


def tally(rows: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    """(failed, warned, passed, all) of the Checker's checks."""
    result = [r.get("result") for r in rows]
    return result.count("fail"), result.count("warn"), result.count("pass"), len(rows)


def line(verdict: str | None, rows: list[dict[str, Any]]) -> str:
    """'Checker: 3 of 11 checks failed', 'Checker: 1 of 11 checks flagged', 'Checker: all 11 passed', 'Checker: not run yet'.
    With no per-check rows the verdict alone is said: 'Checker: failed', 'Checker: flagged', 'Checker: passed'."""
    if verdict not in ("pass", "flag", "fail"):
        return NOT_RUN
    failed, warned, _passed, total = tally(rows)
    if verdict == "pass":
        return f"Checker: all {total} passed" if total else "Checker: passed"
    bad = failed if verdict == "fail" else warned
    word = "failed" if verdict == "fail" else "flagged"
    if not (total and bad):
        return f"Checker: {word}"
    return f"Checker: {bad} of {total} check{'' if total == 1 else 's'} {word}"
