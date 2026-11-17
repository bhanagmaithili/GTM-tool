"""A9-2: the calculator's inputs and result on a web-roi-form lead, Marketing side only."""
from gtm.modules.intake.calculator import FORM_KEY, rows_for


def test_calculator_fields_are_listed_and_known_fields_are_not():
    raw = {"form_key": FORM_KEY, "email": "a@x.example", "company": "Acme", "Monthly invoices": "12000", "Estimated saving": "$310,000", "lead_type": "content_download"}
    assert [(r.label, r.value) for r in rows_for(raw, "sales")] == [("Monthly invoices", "12000"), ("Estimated saving", "$310,000")]


def test_other_forms_partnership_and_empty_show_nothing():
    assert rows_for({"form_key": "web-demo", "Monthly invoices": "1"}, "sales") is None
    assert rows_for({"form_key": FORM_KEY, "Monthly invoices": "1"}, "partnership") is None
    assert rows_for({"form_key": FORM_KEY, "email": "a@x.example"}, "sales") is None
    assert rows_for(None, None) is None
