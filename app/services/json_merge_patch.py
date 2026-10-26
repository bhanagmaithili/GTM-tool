"""JSON Merge Patch (RFC 7386) for the CRM's free-form JSONB columns.

``Deal.qualification`` and ``Contact.enrichment_data`` are written by several
hands at once: the deal drawer's MEDDPICC tab, stage moves stamping close
reasons, AI autofill, the email-log dialog. Each PUT used to replace the whole
column with whatever copy the client last loaded, so two edits a few seconds
apart silently erased each other (a stale drawer wiped ``close_reason_detail``
that the stage move had just written).

Merge-patch semantics fix that without any client coordination:

* objects merge key by key, recursively (a patch that only names
  ``meddpicc.champion`` leaves every other dimension alone);
* an explicit ``null`` removes that key;
* anything else (strings, numbers, lists) replaces the stored value.

A client that still sends the full object gets exactly what it sent, because
every key it holds is restated — so the old full-object writers keep working.
"""
from __future__ import annotations

import copy
from typing import Any


def merge_patch(target: Any, patch: Any) -> Any:
    """Return ``target`` with ``patch`` applied. Never mutates either argument.

    The result is always a new object, which matters for SQLAlchemy: mutating
    a JSONB value in place is not detected as a change and is never written.
    """
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_patch(result.get(key), value)
    return result
