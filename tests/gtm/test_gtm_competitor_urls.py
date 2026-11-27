"""A comparison slot lists the rival's public web addresses; the Research agent gets them first as the pages to fetch. Only public http(s) addresses are kept."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from gtm.modules.content_plan.schemas import SlotBrief, clean_urls
from gtm.modules.content_sequences import v2_research
from gtm.modules.content_sequences.v2_common import Source


def test_addresses_are_trimmed_deduplicated_and_blank_lines_dropped():
    got = SlotBrief(competitor_urls=["  https://rival.com/product ", "", "https://rival.com/product", "http://docs.rival.com/guide"]).competitor_urls
    assert got == ["https://rival.com/product", "http://docs.rival.com/guide"]


@pytest.mark.parametrize("bad", ["rival.com", "ftp://rival.com", "https://localhost/x", "http://127.0.0.1/x", "http://10.0.0.5/x", "http://192.168.1.1", "http://169.254.169.254/latest", "https://intranet.internal/x", "https://nodot/x", "javascript:alert(1)"])
def test_a_local_private_or_non_web_address_is_refused(bad):
    with pytest.raises(ValueError):
        clean_urls([bad])
    with pytest.raises(ValidationError):
        SlotBrief(competitor_urls=[bad])


def test_more_than_five_addresses_are_refused():
    with pytest.raises(ValidationError):
        SlotBrief(competitor_urls=[f"https://rival.com/p{n}" for n in range(6)])


def test_the_research_agent_gets_the_rivals_pages_first_as_the_pages_to_fetch():
    src = Source(channel="Comparison pages", channel_type="seo", brief={"topic": "Beacon vs Rival", "reader": "VP of Professional Services", "competitor": "Rival", "competitor_urls": ["https://rival.com", "https://docs.rival.com"]},
                 old={"source_library": [{"title": "Beacon home", "url": "https://beacon.li", "summary": "Us"}]})
    out = v2_research.build(src, 60_000)
    assert out["seed_urls"] == ["https://rival.com", "https://docs.rival.com", "https://beacon.li"]
    assert out["source_library"][0] == {"title": "Rival (competitor)", "url": "https://rival.com", "summary": ""}


def test_a_slot_without_addresses_sends_what_it_sent_before():
    src = Source(channel="Blog articles", channel_type="seo", brief={"topic": "A topic"}, old={"source_library": [{"title": "Beacon home", "url": "https://beacon.li", "summary": ""}]})
    assert v2_research.build(src, 60_000)["seed_urls"] == ["https://beacon.li"]
