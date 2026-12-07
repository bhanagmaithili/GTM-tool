"""Which channel a lead is placed in, by the Demand gen flow document's rules: click ID first, then UTMs, then the referring site; only a website form can be Direct."""
from __future__ import annotations

import pytest

from gtm.modules.intake.channel import place


def got(attribution: dict, website: bool = False) -> tuple[str, str] | None:
    placed = place(attribution, website=website)
    return (placed["touch_channel"], placed["touch_group"]) if placed else None


@pytest.mark.parametrize(
    ("attribution", "expected"),
    [
        ({"gclid": "x"}, ("Google Ads", "Paid")),
        ({"gbraid": "x"}, ("Google Ads", "Paid")),
        ({"li_fat_id": "x"}, ("LinkedIn Ads", "Paid")),
        ({"rdt_cid": "x"}, ("Reddit Ads", "Paid")),
        ({"fbclid": "x"}, ("Meta Ads", "Paid")),
        ({"fbc": "fb.1.2.x"}, ("Meta Ads", "Paid")),
        ({"utm_source": "google", "utm_medium": "cpc"}, ("Google Ads", "Paid")),
        ({"utm_source": "linkedin", "utm_medium": "paid"}, ("LinkedIn Ads", "Paid")),
        ({"utm_source": "chatgpt", "utm_medium": "paid"}, ("OpenAI Ads", "Paid")),
        ({"utm_source": "reddit", "utm_medium": "social"}, ("Reddit", "Organic social")),
        ({"utm_source": "linkedin", "utm_medium": "social"}, ("LinkedIn", "Organic social")),
        ({"utm_medium": "pr"}, ("Press coverage", "PR")),
        ({"utm_medium": "referral"}, ("Referral", "Referral")),
    ],
)
def test_a_click_id_or_the_utm_tags_place_the_lead(attribution, expected):
    assert got(attribution) == expected


def test_a_click_id_beats_the_utm_tags_and_the_referrer():
    assert got({"gclid": "x", "utm_source": "reddit", "utm_medium": "social", "referrer_url": "https://www.bing.com/"}) == ("Google Ads", "Paid")


@pytest.mark.parametrize(
    ("referrer", "expected"),
    [
        ("https://www.google.com/", ("Google", "Organic search")),
        ("https://www.bing.com/search?q=x", ("Bing", "Organic search")),
        ("https://gemini.google.com/app", ("Gemini", "AI answers")),
        ("https://chatgpt.com/", ("ChatGPT", "AI answers")),
        ("https://www.linkedin.com/feed/", ("LinkedIn", "Organic social")),
        ("https://t.co/abc", ("X", "Organic social")),
        ("https://www.quora.com/q", ("Quora", "Organic social")),
        ("https://partner.example/blog", ("partner.example", "Referral")),
    ],
)
def test_the_referring_site_places_a_lead_with_no_click_id_or_tags(referrer, expected):
    assert got({"referrer_url": referrer}) == expected


def test_our_own_pages_are_not_a_referral_and_a_tagged_link_is_never_called_direct():
    assert got({"referrer_url": "https://beacon.li/blog/x"}, website=True) == ("Direct", "Direct")
    assert got({"utm_source": "newsletter", "utm_medium": "email"}, website=True) == ("Other tagged link", "Other")


def test_only_a_website_form_is_called_direct():
    assert got({}, website=True) == ("Direct", "Direct")
    assert got({}) is None and place({"landing_page_url": "https://beacon.li/x"}) == {}
