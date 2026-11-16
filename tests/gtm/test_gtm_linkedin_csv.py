"""LinkedIn lead form CSV upload: dry run writes nothing, columns matched loosely, the form keys the import, bad rows reported, nothing sent."""
from __future__ import annotations

from sqlalchemy import func, select

from gtm.modules.intake import linkedin_csv
from gtm.modules.intake.models import InboundLeadRecord as Lead
from tests.gtm.factories import bearer, make_user, token_for

CSV = (
    "Lead ID,First Name,Last Name,Work Email,Company Name,Job Title,Phone Number,Country,Created Time,How many implementations a year?\n"
    "L1,Ann,Lee,Ann@Northwind.example,Northwind,VP PS,+1 555,US,2026-11-01,40\n"
    "L2,Bo,Ray,bo@acme.example,Acme,CTO,,UK,2026-11-02,5\n"
    "L3,,,not-an-email,,,,,2026-11-03,1\n"
    "L1,Ann,Lee,Ann@Northwind.example,Northwind,VP PS,+1 555,US,2026-11-01,40\n"
)


async def _post(api, head, form="BigBookLGF", dry=False, body=CSV):
    return await api.post(f"/api/v2/intake/linkedin-form/upload?form={form}&dry_run={'true' if dry else 'false'}", files={"file": ("leads.csv", body.encode(), "text/csv")}, headers=head)


async def _head(db_session):
    user = await make_user(db_session, role="admin")
    await db_session.commit()
    return bearer(token_for(user, "admin"))


async def _count(db_session):
    return await db_session.scalar(select(func.count()).select_from(Lead))


async def test_dry_run_reports_and_writes_nothing_then_the_upload_adds_once(api, db_session):
    head = await _head(db_session)
    dry = (await _post(api, head, dry=True)).json()
    assert (dry["rows"], dry["added"], dry["duplicates"], dry["bad"], dry["dry_run"]) == (4, 2, 1, 1, True)
    assert dry["matched"]["email"] == "Work Email" and dry["kept_as_answers"] == ["How many implementations a year?"]
    assert dry["notes"][0]["row"] == 4 and await _count(db_session) == 0
    sent = await _post(api, head)
    done = sent.json()
    assert sent.status_code == 200, sent.text
    assert (done["added"], done["duplicates"], done["bad"]) == (2, 1, 1) and await _count(db_session) == 2
    lead = await db_session.scalar(select(Lead).where(Lead.email == "ann@northwind.example"))
    assert (lead.form, lead.channel, lead.status, lead.is_test) == ("BigBookLGF", "linkedin_ads:BigBookLGF", "pending", False)
    assert lead.raw["form_answers"] == {"How many implementations a year?": "40"} and lead.raw["lead_type"] == "content_download"
    assert lead.attribution["campaign"] == "BigBookLGF" and lead.attribution["utm_medium"] == "paid"


async def test_the_same_file_twice_adds_nothing_and_a_second_form_is_its_own_import(api, db_session):
    head = await _head(db_session)
    await _post(api, head)
    again = (await _post(api, head)).json()
    assert again["added"] == 0 and again["duplicates"] == 3 and again["bad"] == 1 and await _count(db_session) == 2
    other = (await _post(api, head, form="BigBookLGF_2", dry=True)).json()
    assert other["added"] == 0 and other["duplicates"] == 3  # the same people are still waiting in the inbox


async def test_a_file_with_no_header_rows_or_no_form_is_refused_clearly(api, db_session):
    head = await _head(db_session)
    assert (await _post(api, head, body="Email\n")).status_code == 422
    assert (await _post(api, head, form="   ")).status_code == 422


def test_headers_match_loosely_and_a_tab_file_reads():
    headers, rows = linkedin_csv.read_rows("First Name\tEmail\nAnn\ta@b.example\n".encode())
    assert headers == ["First Name", "Email"] and rows == [{"First Name": "Ann", "Email": "a@b.example"}]
    assert linkedin_csv._BY_HEADER[linkedin_csv._key("Country/Region")] == "country"
