"""Stored links (prospect LinkedIn, account doc links) must be web URLs.

A prospect's linkedin_url of "javascript:..." was saved (200) and rendered as
three clickable links; clicking one ran script in the CRM origin, where the
session token lives. API writes now 422, reads hide legacy unsafe values, and
imports/vendor data drop the bad value but keep the row.
"""
from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.company import CompanyRead, CompanyUpdate
from app.models.contact import Contact, ContactBoardCard, ContactCreate, ContactRead, ContactUpdate
from app.services.account_sourcing import row_to_contact_fields

UNSAFE = ["javascript:alert(document.cookie)", "JaVa\tScRiPt:alert(1)", "data:text/html,<b>x</b>", "vbscript:msgbox(1)"]
SAFE = ["https://www.linkedin.com/in/jane", "http://linkedin.com/in/jane", "linkedin.com/in/jane"]


@pytest.mark.parametrize("model", [ContactCreate, ContactUpdate])
@pytest.mark.parametrize("link", UNSAFE)
def test_contact_writes_reject_non_web_links(model, link):
    with pytest.raises(ValidationError):
        model(first_name="Jane", last_name="Doe", linkedin_url=link)


@pytest.mark.parametrize("model", [ContactCreate, ContactUpdate])
@pytest.mark.parametrize("link", SAFE)
def test_contact_writes_keep_web_links(model, link):
    assert model(first_name="Jane", last_name="Doe", linkedin_url=link).linkedin_url == link


def test_contact_write_blank_link_clears():
    assert ContactUpdate(linkedin_url="   ").linkedin_url is None


def test_contact_reads_hide_legacy_unsafe_links():
    contact = Contact(
        id=uuid4(), first_name="Jane", last_name="Doe", linkedin_url="javascript:alert(1)",
        created_at=datetime(2026, 1, 1), updated_at=datetime(2026, 1, 1),
    )
    read = ContactRead.model_validate(contact)
    assert read.linkedin_url is None
    assert ContactBoardCard.from_read(read).linkedin_url is None
    contact.linkedin_url = "https://linkedin.com/in/jane"
    assert ContactRead.model_validate(contact).linkedin_url == "https://linkedin.com/in/jane"


@pytest.mark.parametrize("field", ["opp_aop_doc_link", "opp_msp_doc_link"])
def test_company_doc_links_validated_on_write_and_hidden_on_read(field):
    with pytest.raises(ValidationError):
        CompanyUpdate(**{field: "javascript:alert(1)"})
    assert getattr(CompanyUpdate(**{field: "https://docs.google.com/x"}), field) == "https://docs.google.com/x"
    read = CompanyRead.model_validate({
        "id": uuid4(), "name": "Acme", "domain": "acme.com", field: "javascript:alert(1)",
        "created_at": datetime(2026, 1, 1), "updated_at": datetime(2026, 1, 1),
    })
    assert getattr(read, field) is None


def test_import_drops_unsafe_linkedin_but_keeps_the_row():
    fields = row_to_contact_fields(
        {"first name": "Jane", "last name": "Doe", "linkedin": "javascript:alert(1)//linkedin.com"},
        {"name": "Acme"},
    )
    assert fields is not None
    assert fields["first_name"] == "Jane"
    assert fields["linkedin_url"] is None


def test_import_keeps_a_safe_linkedin():
    fields = row_to_contact_fields(
        {"first name": "Jane", "last name": "Doe", "linkedin": "https://www.linkedin.com/in/jane"},
        {"name": "Acme"},
    )
    assert fields["linkedin_url"] == "https://www.linkedin.com/in/jane"
