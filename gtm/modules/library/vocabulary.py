"""The Data room's categories: a workspace picklist, so sales ops can rename, reorder and add them without a release."""
from __future__ import annotations

from gtm.platform.picklists import FieldMeta, FlagGroup, register
from gtm.platform.picklists import PicklistOption as O

ENTITY = "library"

# The classic tabs, in their order; "internal" marks categories whose new items start internal.
CATEGORIES = register(ENTITY, "category", [
    O(value="documentation", label="Knowledge pool", color="blue", hint="SOPs, guides and reference docs.", flags={"internal": True}),
    O(value="decks", label="Decks", color="green", hint="Pitch and sales decks."),
    O(value="videos", label="Videos", color="purple", hint="Product demo videos."),
    O(value="demo_recordings", label="Demo recordings", color="amber", hint="Client call recordings.", flags={"internal": True}),
    O(value="post_poc_collaterals", label="Post-POC collateral", color="teal", hint="Post-POC handoff material."),
], FieldMeta(title="Data room categories", description="The Data room's tabs. Items keep their category's value, so rename a category rather than removing it.",
             groups=(FlagGroup("Starts internal", {"internal": "New items are internal: never sent to customers"}),)))  # fmt: skip
