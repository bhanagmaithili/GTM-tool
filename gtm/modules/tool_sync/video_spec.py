"""Prebuilt demo videos (C29-1): a place for the video tool's key before the tool is chosen. It calls nothing.

Test connection says plainly that no tool is chosen, and a run reads nothing, so even switched on it writes no number. When the tool is chosen this
spec gets its client, its test and its fetch (views by viewer as account signals and the metric store); the key already saved stays.
"""

from __future__ import annotations

from datetime import date

from gtm.integrations.brevo import ToolError
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec


def _client(values: dict[str, str]) -> None:
    return None  # no outside service yet


async def _test(client: None) -> str:
    raise ToolError("No tool chosen yet. Nothing was contacted. Once the video tool is chosen, this checks the key.")


async def _fetch(client: None, week: date) -> list[Site]:
    return []


SPEC = ToolSpec(
    tool="video",
    label="Video tool (not chosen yet)",
    about="For the prebuilt demo videos. The tool is not chosen yet, so this only keeps a key for later and contacts nothing. Off by default.",
    fields=(Field("api_key", "Video tool API key", secret=True),),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="Type video views in Control panel > Edit tiles and numbers.",
    keys=(),
)
