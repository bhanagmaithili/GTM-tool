"""Where the v2 workflows' answers meet the CRM's own answer shape: called by agent_contract.normalise for a contract_version 1.0 answer, it hands the answer's ``result`` to every registered reader (v2_registry), each of which adds the draft, the check or the
package (or a partial status with a reason) for its own workflow, so the existing finish code (finish_draft, recheck.finish_recheck, finish_package) takes them in unchanged. Nothing here sends, writes or spends."""
from __future__ import annotations

from typing import Any

from gtm.modules.content_sequences import v2_registry


def lift(parsed: dict[str, Any], result: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """``out`` (the answer with its result unwrapped) plus what each registered reader finds in ``result``. A key the answer already has is left alone by the readers."""
    out = dict(out)
    for reader in v2_registry.readers():
        out = reader(parsed, result, out)
    return out
