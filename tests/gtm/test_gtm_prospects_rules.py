"""The ported persona and time-zone rules must agree with the legacy ones."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.persona_classifier import classify_persona as legacy_persona
from app.services.timezone_infer import infer_timezone as legacy_timezone
from gtm.modules.prospects.persona import classify_persona
from gtm.modules.prospects.timezones import infer_timezone

PEOPLE = [
    ("Senior Director of Professional Services", "director"),
    ("Implementation Coordinator", "entry"),
    ("Cofounder", None),
    ("Chief Financial Officer", None),
    ("VP of People", None),
    ("Head of Engineering", None),
    ("Director of Implementation", "director"),
    (None, "director"),
    (None, "c_suite"),
    ("Talent Acquisition Partner", "manager"),
    ("Platform Lead", None),
    ("Account Executive", "senior"),
    (None, None),
]


@pytest.mark.parametrize(("title", "seniority"), PEOPLE)
def test_persona_matches_the_legacy_classifier(title, seniority):
    assert classify_persona(title, seniority) == legacy_persona(SimpleNamespace(title=title, seniority=seniority))


PLACES = [
    dict(phone="+44 20 7946 0000"),
    dict(phone="+91 98450 12345"),
    dict(phone="+1 512 555 0134"),
    dict(phone="+1 415 555 0101"),
    dict(phone="+61 2 9374 4000"),
    dict(phone="12345"),
    dict(company_hq="Austin, TX, United States"),
    dict(company_hq="Bengaluru, India"),
    dict(company_region="EMEA", company_name="Acme"),
    dict(),
]


@pytest.mark.parametrize("place", PLACES)
def test_time_zone_matches_the_legacy_inference(place):
    args = {"phone": None, "company_hq": None, "company_region": None, "company_name": None, **place}
    assert infer_timezone(**args) == legacy_timezone(**args)
