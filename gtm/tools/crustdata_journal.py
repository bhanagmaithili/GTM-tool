"""The journal of a Crustdata backfill run (one JSON object a line) and the rules that stop it. Shared by the tool and its undo."""
from __future__ import annotations

import json
import os
from typing import Any

from gtm.platform.types import utc_now_naive

# Stop rules, the same as the listed-contacts enricher (and for the same reasons): a run that keeps failing or matching strangers spends credits for nothing.
MAX_ERRORS, MAX_ERROR_SHARE, MIN_FOR_SHARE, MAX_MISMATCH_SHARE = 5, 0.20, 5, 0.40


def write(path: str | None, event: dict[str, Any]) -> None:
    if not path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a") as handle:
        handle.write(json.dumps({"at": utc_now_naive().isoformat() + "Z", **event}, default=str) + "\n")


def read(path: str) -> list[dict[str, Any]]:
    try:
        with open(path) as handle:
            return [json.loads(line) for line in handle if line.strip()]
    except FileNotFoundError:
        return []


def done_ids(path: str) -> set[str]:
    """Units already finished in this journal: a rerun with the same journal resumes after them."""
    return {str(event["id"]) for event in read(path) if event.get("event") == "unit" and event.get("id") and not event.get("errored") and event.get("outcome") != "error"}


def stop_reason(calls: int, errors: int, mismatches: int, out_of_credits: bool) -> str | None:
    if out_of_credits:
        return "Crustdata said the account is out of credits"
    if errors > MAX_ERRORS or (calls and errors / calls > MAX_ERROR_SHARE):
        return f"Crustdata returned errors on {errors} of {calls} lookups"
    if calls >= MIN_FOR_SHARE and mismatches / calls > MAX_MISMATCH_SHARE:
        return f"{mismatches} of {calls} lookups came back as a different person"
    return None
