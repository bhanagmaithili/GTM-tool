"""Every tool a piece can be published to, by slot. Adding a tool is one adapter file (exporting ADAPTER) and its name in MODULES. A slot row with no adapter here is not built yet and does nothing."""
from __future__ import annotations

import importlib

from gtm.modules.content.tool_publish import Adapter

MODULES = ("tool_publish_linkedin", "tool_publish_brevo", "tool_publish_gmail_draft", "tool_publish_framer")  # each is its own change; one that is not on this build is skipped
ADAPTERS: dict[str, Adapter] = {}

for _name in MODULES:
    try:
        _adapter: Adapter = importlib.import_module(f"gtm.modules.content.{_name}").ADAPTER
    except ModuleNotFoundError as error:
        if error.name != f"gtm.modules.content.{_name}":
            raise
        continue
    ADAPTERS[_adapter.slot] = _adapter


def for_kind(kind: str) -> Adapter | None:
    return next((a for a in ADAPTERS.values() if kind in a.kinds), None)
