"""X-4: the page a lead landed on, tidied, and the counts."""
from gtm.modules.intake.by_page import NO_PAGE, page_of


def test_page_drops_query_and_trailing_slash():
    assert page_of("https://beacon.li/case-study/acme/?utm_source=x#top") == "beacon.li/case-study/acme"
    assert page_of("https://beacon.li/") == "beacon.li/"


def test_no_page_and_non_address():
    assert page_of(None) == NO_PAGE and page_of("  ") == NO_PAGE
    assert page_of("/pricing?a=1") == "/pricing"
