"""Prospect name edits from the detail page (PUT /contacts/{id}).

first_name and last_name are NOT NULL columns, so a blank or null name used to
pass validation and fail at the database as a 500. Names are trimmed; a first
name is required, a missing last name is stored as "".
"""
import pytest
from pydantic import ValidationError

from app.models.contact import ContactUpdate


@pytest.mark.parametrize("value", [None, "", "   "])
def test_first_name_cannot_be_blank(value):
    with pytest.raises(ValidationError):
        ContactUpdate.model_validate({"first_name": value})


def test_names_are_trimmed_and_blank_last_name_is_empty():
    update = ContactUpdate.model_validate({"first_name": "  Silvio ", "last_name": None})
    assert update.first_name == "Silvio"
    assert update.last_name == ""
    assert update.model_dump(exclude_unset=True) == {"first_name": "Silvio", "last_name": ""}


def test_names_left_out_stay_unset():
    assert ContactUpdate.model_validate({"title": "VP Sales"}).model_dump(exclude_unset=True) == {"title": "VP Sales"}
