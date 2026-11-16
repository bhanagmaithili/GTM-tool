"""D39-4: demo requests from case-study pages have their own source."""
from gtm.modules.intake.lead_source import CASE_STUDY_SOURCE, source_for


def test_case_study_demo_request_has_its_source():
    assert source_for("demo_request", "https://beacon.li/case-study/acme?utm_source=x") == CASE_STUDY_SOURCE
    assert source_for("demo_request", "https://beacon.li/highradius-casestudy") == CASE_STUDY_SOURCE


def test_other_pages_and_types_do_not():
    assert source_for("demo_request", "https://beacon.li/pricing") is None
    assert source_for("content_download", "https://beacon.li/case-study/acme") is None
    assert source_for("demo_request", None) is None
