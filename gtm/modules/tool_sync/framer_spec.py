"""Framer (website): a place for the Framer project's key, so a page can be put in a CMS collection as a DRAFT. It reads no numbers.

Test connection reads the project's collections only and says, in plain words, for each Framer channel (Pillar pages, Comparison pages, Blog articles) whether its collection is there and which fields are missing or mistyped.
Switched on or off here, it writes no metric value. Putting a page in Framer is the publish slot's job (the piece's own card), and a person makes it live in Framer.
"""

from __future__ import annotations

from datetime import date

from gtm.integrations.framer import Framer, ToolError
from gtm.modules.content.tool_publish_framer_channels import CHANNELS
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec


def _client(values: dict[str, str]) -> Framer:
    return Framer(values["api_key"], values["project_url"])


def _required_unfilled(collection: dict, channel) -> list[str]:  # noqa: ANN001
    """Fields Framer says are required that the CRM never fills (not one it writes, and not the slug, which it always sets), each with its type."""
    filled = {*channel.required, *channel.optional, "Slug"}
    return [f'{i["name"]} ({i["type"]})' for i in collection.get("field_info") or [] if i.get("required") and i["name"] not in filled]


async def _test(client: Framer) -> str:
    found = await client.collections()
    if not found:
        return "working: the project has no CMS collections yet."
    parts = []
    for channel in CHANNELS:
        collection = next((c for c in found if c["name"] == channel.collection), None)
        if collection is None:
            parts.append(f'no collection named "{channel.collection}" yet ({channel.label}).')
        elif lacking := [name for name in channel.required if name not in collection["fields"]]:
            parts.append(f'"{channel.collection}" is there but is missing: {", ".join(lacking)}. Names must match exactly.')
        else:
            parts.append(f'"{channel.collection}" is there with every field the CRM fills in.')
        if collection is not None:
            if unfilled := _required_unfilled(collection, channel):
                parts.append(f'Framer requires these too, which the CRM does not fill: {", ".join(unfilled)}. A person may need to fill them in Framer before the draft can be saved or made live.')
    return "working: " + " ".join(parts)


async def _fetch(client: Framer, day: date) -> list[Site]:
    return []  # nothing to read on a schedule


SPEC = ToolSpec(
    tool="framer",
    label="Framer (website)",
    about="Where approved pages are put in the website's Framer CMS as drafts. The CRM never makes a page live: a person does that in Framer. Reads no numbers. Off by default.",
    fields=(Field("project_url", "Framer project URL"), Field("api_key", "Framer API key (from the site settings)", secret=True)),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="",
    keys=(),
)
__all__ = ["SPEC", "ToolError"]
