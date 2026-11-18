"""Every tool a piece can be published to, by slot. Adding a tool is one adapter file (exporting ADAPTER) and its name in MODULES. A slot row with no adapter here is not built yet and does nothing."""
from __future__ import annotations

import importlib

from gtm.modules.content.tool_publish import Adapter

MODULES = ("tool_publish_linkedin", "tool_publish_brevo", "tool_publish_gmail_draft", "tool_publish_framer", "tool_publish_youtube")  # each is its own change; one that is not on this build is skipped
ADAPTERS: dict[str, Adapter] = {}

for _name in MODULES:
    try:
        _module = importlib.import_module(f"gtm.modules.content.{_name}")
    except ModuleNotFoundError as error:
        if error.name != f"gtm.modules.content.{_name}":
            raise
        continue
    for _adapter in getattr(_module, "ADAPTERS", None) or (_module.ADAPTER,):  # a module exports one ADAPTER, or several in ADAPTERS (the Framer channels)
        ADAPTERS[_adapter.slot] = _adapter


def for_kind(kind: str) -> Adapter | None:
    """The first adapter for a kind, whatever the channel (for callers with no piece in hand). Where a kind is shared by channels, use for_piece."""
    return next((a for a in ADAPTERS.values() if kind in a.kinds), None)


def for_piece(piece) -> Adapter | None:
    """The adapter for this piece: its kind and its plan channel. A Case study (kind article) never reaches the Blog articles slot."""
    return next((a for a in ADAPTERS.values() if a.accepts(piece)), None)
