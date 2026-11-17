"""A9-2 / the ROI estimate: the calculator block on a web-roi-form lead (Marketing side only), with the results worked out by the CRM."""
import math

import pytest

from gtm.modules.intake import roi_model
from gtm.modules.intake.calculator import FORM_KEY, rows_for

FULL = {"Implementations per year": "30", "Avg implementation length (weeks)": "20", "PS / implementation team size": "40", "Avg loaded cost per consultant (USD/yr)": "$150,000"}


def rows(**extra):
    out = rows_for({"form_key": FORM_KEY, "email": "a@x.example", "company": "Acme", **FULL, **extra}, "sales")
    return {r.label: r.value for r in out or []}


@pytest.mark.parametrize("text, number", [("$1,200,000", 1_200_000), ("12,000", 12000), ("7", 7), ("40.5", 40.5), (" 150000 USD ", 150000), (40, 40)])
def test_messy_numbers_parse(text, number):
    assert roi_model.parse_number(text) == number


@pytest.mark.parametrize("junk", ["", None, "abc", "0", "-5", "1e999", "$", "12 weeks", float("nan"), float("inf"), True, "1,2,3x"])
def test_junk_is_not_a_number(junk):
    assert roi_model.parse_number(junk) is None


def test_the_four_formulas():
    got = rows()
    assert got["Estimated hours saved per year"] == "28,800 (estimate)"  # 40 x 1800 x 0.40
    assert got["Estimated annual saving (USD)"] == "2,400,000 (estimate)"  # 40 x 150000 x 0.40
    assert got["Faster go-live (weeks)"] == "8.0 (estimate)"  # 20 x 0.40
    assert got["Payback (months)"] == "1.0 (estimate)"  # 150000 / 2400000 x 12 = 0.75, minimum 1
    assert "Not worked out" not in got
    assert got["Implementations per year"] == "30"  # the inputs are shown as sent


def test_payback_over_the_minimum():
    got = rows(**{"PS / implementation team size": "2", "Avg loaded cost per consultant (USD/yr)": "100000"})
    assert got["Estimated annual saving (USD)"] == "80,000 (estimate)"
    assert got["Payback (months)"] == "22.5 (estimate)"  # 150000 / 80000 x 12


def test_a_missing_or_zero_input_names_what_is_needed_and_never_divides():
    got = rows(**{"Avg loaded cost per consultant (USD/yr)": "0"})
    assert "Estimated annual saving (USD)" not in got and "Payback (months)" not in got
    assert got["Estimated hours saved per year"] and got["Faster go-live (weeks)"]
    assert got["Not worked out"] == "needs a number for: Avg loaded cost per consultant (USD/yr)"
    none = rows_for({"form_key": FORM_KEY, "Implementations per year": "abc", "PS / implementation team size": "-3"}, "sales")
    values = {r.label: r.value for r in none}
    assert not any("(estimate)" in v for v in values.values()) and "needs a number for" in values["Not worked out"]
    assert all(not math.isnan(float(v.split()[0].replace(",", ""))) for v in values.values() if v[0].isdigit())


def test_a_result_the_sender_supplies_does_not_override_ours():
    got = rows(**{"Estimated annual saving (USD)": "999", "Payback (months)": "0.1", "estimated hours saved per year (estimate)": "1"})
    assert got["Estimated annual saving (USD)"] == "2,400,000 (estimate)"
    assert got["Payback (months)"] == "1.0 (estimate)"
    assert got["Estimated hours saved per year"] == "28,800 (estimate)"
    assert not any(value in ("999", "0.1", "1") for value in got.values())


def test_label_spellings_are_matched_loosely_and_constants_live_in_one_place():
    got = rows_for({"form_key": FORM_KEY, "ps implementation team size": "10", "avg loaded cost per consultant (usd/yr)": "100,000"}, "sales")
    assert {r.label: r.value for r in got}["Estimated annual saving (USD)"] == "400,000 (estimate)"
    assert set(roi_model.CONSTANTS) == {"hours_per_consultant_year", "reduction", "platform_cost_usd", "min_payback_months"}


def test_other_forms_partnership_and_empty_show_nothing():
    assert rows_for({"form_key": "web-demo", **FULL}, "sales") is None
    assert rows_for({"form_key": FORM_KEY, **FULL}, "partnership") is None
    assert rows_for({"form_key": FORM_KEY, "email": "a@x.example"}, "sales") is None
    assert rows_for(None, None) is None
