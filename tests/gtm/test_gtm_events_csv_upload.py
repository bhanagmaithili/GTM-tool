"""Feedback item 6: the CSV upload on the booth capture screen: sample template, dry run first, dedupe, event leads, and the event's name as a tag on existing accounts."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from gtm.modules.events import during_csv_upload as upload
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.rep_tags.models import TagLinkRecord, TagRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_events_during import V1, an_event, body, counts

# A real export: a BOM, semicolons, a quoted cell holding a comma, a column we don't read, a blank row, the same email in two cases, a bad email and a row of the template.
FILE = (
    "﻿First name;Last name;Email;Company;Title;Phone;Notes;Badge ID\r\n"
    'Ann;Lee;ann@northwind.example;Northwind;CFO;;"asked about pricing, wants a demo";B-1\r\n'
    'Bo;Kim;bo@elsewhere.example;"Elsewhere, Ltd";VP;+44 20 7946 0000;;B-2\r\n'
    ";;;;;;;\r\n"
    "Ann;Lee;ANN@northwind.example;Northwind;CFO;;again;B-3\r\n"
    "Cy;Foe;cy@gamma.example;;Head of CS;;;B-4\r\n"
    "Di;Ray;di@already.example;Already Co;COO;;;B-5\r\n"
    "Ed;Wu;not-an-email;Delta;CTO;;;B-6\r\n"
    f"Fay;Poe;jane.doe@{upload.SAMPLE_DOMAIN};Example Corp;VP;;;B-7\r\n"
    "Gus;Hall;gus@other-event.example;Other Co;CEO;;;B-8\r\n"
).encode()


async def setup(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = bearer(token_for(rep, "ae"))
    northwind = await make_account(db_session, name="Northwind", domain="northwind.example")
    gamma = await make_account(db_session, name="Gamma Inc", domain="gamma-inc.example")
    contact = await make_prospect(db_session, gamma, first_name="Cy", last_name="Foe", email="cy@gamma.example")
    event = await an_event(db_session, name="Gainsight Pulse London")
    other = await an_event(db_session, name="SaaStr Annual")
    event_id, other_id = event.id, other.id
    for target, person in ((event_id, {"name": "Di Ray", "email": "di@already.example", "company": "Already Co"}), (other_id, {"name": "Gus Hall", "email": "gus@other-event.example", "company": "Other Co"})):
        assert (await api.post(f"{V1}/{target}/leads", json=body(**person), headers=token)).status_code == 201
    return token, event_id, northwind, gamma, contact


async def post(api, event_id, token, dry_run, content=FILE):
    return await api.post(f"{V1}/{event_id}/csv-upload?dry_run={'true' if dry_run else 'false'}", files={"file": ("scans.csv", content, "text/csv")}, headers=token)


async def tag_links(db_session):
    return (await db_session.execute(select(TagRecord.name, TagRecord.shared, TagLinkRecord.company_id, TagLinkRecord.contact_id).join(TagLinkRecord, TagLinkRecord.tag_id == TagRecord.id))).all()


async def test_the_dry_run_sorts_every_row_and_writes_nothing(api, db_session):
    token, event_id, northwind, gamma, contact = await setup(api, db_session)
    leads_before, before = await db_session.scalar(select(func.count()).select_from(Lead)), await counts(db_session)
    sent = await post(api, event_id, token, True)
    assert sent.status_code == 200, sent.text
    out = sent.json()
    assert out["dry_run"] and out["rows"] == 8  # the blank row is not a row
    assert (out["new"], out["repeat_in_file"], out["already_event_lead"], out["invalid"]) == (3, 1, 2, 2)
    assert out["matches_account"] == 2 and out["matches_contact"] == 1  # Northwind, and Gamma through Cy, who is also a contact; Bo, Di and Gus match nothing
    assert out["ignored_columns"] == ["Badge ID"] and "Badge ID" in out["message"]
    by_row = {line["row"]: line for line in out["lines"]}
    assert by_row[2]["outcome"] == "new" and by_row[2]["account"] == "Northwind"
    assert by_row[3]["company"] == "Elsewhere, Ltd" and by_row[3]["account"] is None
    assert by_row[5]["outcome"] == "repeat_in_file"  # the same email in capitals, two rows after the blank one
    assert by_row[6]["contact"] == "Cy Foe" and by_row[6]["account"] == "Gamma Inc"
    assert by_row[7]["note"] == "Already a lead of this event."
    assert by_row[8]["outcome"] == "invalid" and "isn't an email address" in by_row[8]["note"]
    assert by_row[9]["note"] == "That is a row of the sample template."
    assert by_row[10]["note"] == "Already a lead of SaaStr Annual."
    assert await db_session.scalar(select(func.count()).select_from(Lead)) == leads_before and await counts(db_session) == before
    assert await tag_links(db_session) == []


async def test_the_import_adds_event_leads_once_and_tags_existing_accounts_and_contacts_with_the_event(api, db_session):
    token, event_id, northwind, gamma, contact = await setup(api, db_session)
    before = await counts(db_session)
    done = await post(api, event_id, token, False)
    assert done.status_code == 200, done.text
    out = done.json()
    assert (out["new"], out["tagged_accounts"], out["tagged_contacts"], out["tag"]) == (3, 2, 1, "Gainsight Pulse London")
    mine = (await db_session.execute(select(Lead, EventLeadDetailRecord).join(EventLeadDetailRecord, EventLeadDetailRecord.lead_id == Lead.id).where(EventLeadDetailRecord.event_id == event_id))).all()
    csv_rows = {lead.email: (lead, det) for lead, det in mine if det.source == "csv"}
    assert set(csv_rows) == {"ann@northwind.example", "bo@elsewhere.example", "cy@gamma.example"} and len(mine) == 4  # plus Di, captured by hand
    ann, ann_det = csv_rows["ann@northwind.example"]
    assert ann_det.rating == "cold" and ann.channel == "events:Gainsight Pulse London" and ann.source == "import" and ann.phone is None
    assert ann_det.note == "asked about pricing, wants a demo"  # the quoted comma stayed in one cell
    assert csv_rows["bo@elsewhere.example"][0].company_name == "Elsewhere, Ltd" and csv_rows["bo@elsewhere.example"][0].phone == "+44 20 7946 0000"
    assert sorted((name, shared, c is not None, p is not None) for name, shared, c, p in await tag_links(db_session)) == [("Gainsight Pulse London", True, False, True), ("Gainsight Pulse London", True, True, False), ("Gainsight Pulse London", True, True, False)]
    tagged = {c for _, _, c, _ in await tag_links(db_session) if c} | {p for _, _, _, p in await tag_links(db_session) if p}
    assert tagged == {northwind, gamma, contact}
    assert await counts(db_session) == before  # no account, person, deal or sourcing row was made


async def test_the_same_file_again_creates_and_tags_nothing_twice(api, db_session):
    token, event_id, *_ = await setup(api, db_session)
    assert (await post(api, event_id, token, False)).status_code == 200
    leads = await db_session.scalar(select(func.count()).select_from(Lead))
    again = (await post(api, event_id, token, False)).json()
    assert again["new"] == 0 and again["already_event_lead"] == 5 and again["tagged_accounts"] == 0 and again["tagged_contacts"] == 0
    assert await db_session.scalar(select(func.count()).select_from(Lead)) == leads
    assert await db_session.scalar(select(func.count()).select_from(TagRecord)) == 1 and len(await tag_links(db_session)) == 3


async def test_a_team_tag_of_that_name_is_reused_not_doubled(api, db_session):
    token, event_id, northwind, *_ = await setup(api, db_session)
    other = await make_user(db_session, role="sdr")
    db_session.add(TagRecord(owner_id=other, name="gainsight pulse london", shared=True))
    await db_session.commit()
    assert (await post(api, event_id, token, False)).status_code == 200
    assert await db_session.scalar(select(func.count()).select_from(TagRecord)) == 1


async def test_a_tab_separated_file_without_emails_is_read_by_name_and_company(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = bearer(token_for(rep, "ae"))
    event = await an_event(db_session)
    event_id = event.id
    tsv = b"Name\tCompany\nAda Byron\tAnalytical Ltd\nAda Byron\tAnalytical Ltd\nOnly Name\t\n"
    out = (await post(api, event_id, token, True, tsv)).json()
    assert (out["new"], out["repeat_in_file"], out["invalid"]) == (1, 1, 1)
    assert (await post(api, event_id, token, False, tsv)).status_code == 200
    again = (await post(api, event_id, token, True, tsv)).json()
    assert again["new"] == 0 and again["already_event_lead"] == 1


async def test_the_sample_template_downloads_and_uploads_as_nothing_to_add(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = bearer(token_for(rep, "ae"))
    event = await an_event(db_session)
    event_id = event.id
    got = await api.get(f"{V1}/during/csv-template", headers=token)
    assert got.status_code == 200 and got.headers["content-type"].startswith("text/csv") and "event-leads-template.csv" in got.headers["content-disposition"]
    assert got.text.splitlines()[0] == "First name,Last name,Email,Company,Title,Phone,Notes"
    out = (await post(api, event_id, token, False, got.content)).json()
    assert out["new"] == 0 and out["invalid"] == 2  # the example rows are never turned into leads


@pytest.mark.parametrize("content", [b"", b"Company,Notes\nA,b\n", b"Email\n"])
async def test_a_file_that_cannot_be_used_is_refused(api, db_session, content):
    rep = await make_user(db_session, role="ae")
    event = await an_event(db_session)
    event_id = event.id
    assert (await post(api, event_id, bearer(token_for(rep, "ae")), True, content)).status_code == 422


def test_the_row_limit_is_generous_and_still_a_limit(monkeypatch):
    assert upload.MAX_ROWS >= 10000
    monkeypatch.setattr(upload, "MAX_ROWS", 2)
    with pytest.raises(ValueError, match="At most 2 rows"):
        upload.read(b"Email\na@x.example\nb@x.example\nc@x.example\n")
