"""Every list Settings > Fields & options is meant to show has a heading on that screen: a registered list whose entity has no heading is hidden from admins."""
from __future__ import annotations

import re
from pathlib import Path

import gtm.app  # noqa: F401  so every module has registered its lists
from gtm.platform import picklists

# Found hidden when this test was written and left as it was (not Marketing's): the Library owner decides whether it gets a heading.
KNOWN_HIDDEN = {"library.category"}
ENTITIES = Path(__file__).resolve().parents[2] / "frontend/src/features/settings/fields/entities.ts"


def test_every_editable_list_has_a_heading_on_the_fields_screen():
    headings = set(re.findall(r'key:\s*"([a-z_]+)"', ENTITIES.read_text()))
    hidden = sorted(f"{entity}.{field}" for (entity, field), meta in picklists.registered().items() if meta.section == "fields" and entity not in headings and f"{entity}.{field}" not in KNOWN_HIDDEN)
    assert hidden == [], f"these lists would not show in Settings > Fields & options: {hidden}"
