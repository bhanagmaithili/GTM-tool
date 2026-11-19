"""The package call's campaign pattern uses the plain channel key: a plan channel's trailing count ('Pillar pages (5)') is not part of it. Pure: nothing is sent."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from gtm.modules.content_sequences import package_spec


@pytest.mark.parametrize(
    "channel,key",
    [("Pillar pages (5)", "pillar-pages"), ("Pillar pages", "pillar-pages"), ("LinkedIn company page (4 new)", "linkedin-company-page"), ("Newsletter (2) (draft)", "newsletter"), ("LinkedIn founder & leader posts (8)", "linkedin-founder-leader-posts"), (None, "web"), ("", "web")],
)
def test_the_channel_key_has_no_trailing_count(channel, key):
    piece = SimpleNamespace(kind="page", channel=channel, program="A Be found")
    rules = package_spec.utm_rules(piece, "202611")  # type: ignore[arg-type]
    assert list(rules["source_by_channel"]) == [key] and list(rules["medium_by_channel"]) == [key]
    assert rules["campaign_pattern"] == f"a-be-found-{key}-202611-{{slug}}"
