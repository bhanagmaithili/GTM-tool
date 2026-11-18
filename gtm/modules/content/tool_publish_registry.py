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


def channel_gap(piece) -> str | None:
    """Plain words when a piece of a Framer kind cannot reach Framer only because its channel is blank, or (a Comparison page) is not the Framer channel. None when an adapter takes it, or when no Framer channel is meant."""
    if for_piece(piece) is not None or piece.status == "posted":
        return None
    bound = [a for a in ADAPTERS.values() if piece.kind in a.kinds and a.channels]
    if not bound:
        return None
    from gtm.modules.content_sequence_templates.plan_match import key_of  # lazy, as in Adapter.accepts

    wanted = " or ".join(sorted({name for a in bound for name in a.channels}))
    if not key_of(piece.channel):
        return f"This piece has no channel, so it cannot go to Framer. Make it again with the channel typed exactly as {wanted} (New piece, Channel), or ask an admin."
    if piece.kind == "comparison_page":
        return f'This piece\'s channel ("{piece.channel}") is not the Framer channel, so it cannot go to Framer. Make it again with the channel typed exactly as {wanted}, or ask an admin.'
    return None
