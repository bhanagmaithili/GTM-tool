"""MEDDPICC levels: validated on write, tolerated on read.

One deal whose qualification carried a string level ("2" or junk) used to make
compute_meddpicc_score raise a TypeError on `"2" > 0`, which 500'd /deals/board
for every user, because PUT /deals accepted any JSON for qualification.
"""
import pytest
from pydantic import ValidationError

from app.models.deal import DealCreate, DealUpdate, compute_meddpicc_score, meddpicc_level
from app.services.deal_flags import compute_deal_flags


def _qual(levels: dict, notes: bool = True) -> dict:
    details = {field: {"notes": "evidence"} for field in levels} if notes else {}
    return {"meddpicc": levels, "meddpicc_details": details}


@pytest.mark.parametrize(
    "raw, expected",
    [(2, 2), ("2", 2), (" 3 ", 3), (0, 0), (None, 0), ("high", 0), (True, 0), (7, 3), (-1, 0), (2.0, 2), ({}, 0)],
)
def test_meddpicc_level_reads_legacy_values_without_raising(raw, expected):
    assert meddpicc_level(raw) == expected


def test_score_tolerates_string_and_junk_levels():
    qualification = _qual({"metrics": "2", "champion": "confirmed", "competition": 3})
    # "2" counts as 2, junk counts as not started, the int still counts.
    assert compute_meddpicc_score(qualification) == round((2 + 3) / 24 * 100)


def test_flags_tolerate_junk_levels():
    summary = compute_deal_flags(_qual({"metrics": "confirmed", "champion": "3"}))
    assert summary["flags"]["metrics"] == "red"
    assert summary["flags"]["champion"] == "green"


@pytest.mark.parametrize("model", [DealCreate, DealUpdate])
@pytest.mark.parametrize("bad", [4, -1, "high", True, 2.5, [1]])
def test_write_rejects_levels_outside_0_to_3(model, bad):
    with pytest.raises(ValidationError):
        model(name="Acme", qualification={"meddpicc": {"metrics": bad}})


@pytest.mark.parametrize("model", [DealCreate, DealUpdate])
def test_write_normalises_digit_strings_and_keeps_explicit_null(model):
    payload = model(name="Acme", qualification={"meddpicc": {"metrics": "2", "champion": None, "competition": 1}})
    assert payload.qualification["meddpicc"] == {"metrics": 2, "champion": None, "competition": 1}


def test_write_rejects_non_object_meddpicc():
    with pytest.raises(ValidationError):
        DealUpdate(qualification={"meddpicc": [1, 2, 3]})
    with pytest.raises(ValidationError):
        DealUpdate(qualification="not an object")


def test_write_leaves_other_qualification_keys_alone():
    payload = DealUpdate(qualification={"close_reason_detail": "x", "meddpicc_details": {"metrics": {"notes": "n"}}})
    assert payload.qualification == {"close_reason_detail": "x", "meddpicc_details": {"metrics": {"notes": "n"}}}
