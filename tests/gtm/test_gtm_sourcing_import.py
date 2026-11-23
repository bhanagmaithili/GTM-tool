"""Account import by company name + domain: a read-only preview, then rows in Account Research marked Imported, no account until the reviewer approves. No caps. Nothing is sent."""
from __future__ import annotations


import pytest
from sqlalchemy import func, select, text

from gtm.modules.sourcing import import_accounts as imp
from gtm.modules.sourcing.import_schemas import SourcingImportAccountsIn
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for

URL = "/api/v2/sourcing/import"
CSV = '﻿Company Name,Website\n"Acme, Inc.",https://www.Acme.com/about?x=1\nBeta Labs,BETA.IO\nGmail Co,someone@gmail.com\nGmail Two,gmail.com\nJunk,not a domain\nNo Domain,\nBeta Again,beta.io\n'


def body(section: str = "sales", **fields) -> dict:
    return {"section": section, **fields}


async def reviewer(db_session, capability: str = "review_sales_sourcing", *extra: str):
    user = await make_user(db_session, role="sdr", name="Annie Reviewer")
    db_session.add_all([UserPermissionRecord(user_id=user, capability=cap, allowed=True) for cap in (capability, *extra)])
    await db_session.flush()
    return bearer(token_for(user, "sdr"))


def test_the_reader_handles_a_bom_quotes_other_delimiters_and_headerless_lists():
    rows = imp.read_rows(SourcingImportAccountsIn(section="sales", text=CSV))
    assert (rows[0].company, rows[0].domain) == ("Acme, Inc.", "https://www.Acme.com/about?x=1") and len(rows) == 7
    semicolons = imp.read_rows(SourcingImportAccountsIn(section="sales", text="name;domain\nOne;one.com\nTwo;two.com\n"))
    assert [(r.company, r.domain) for r in semicolons] == [("One", "one.com"), ("Two", "two.com")]
    tabs = imp.read_rows(SourcingImportAccountsIn(section="sales", text="One\tone.com\nTwo\ttwo.com"))  # no header: company, then domain
    assert [(r.company, r.domain) for r in tabs] == [("One", "one.com"), ("Two", "two.com")]
    only_domains = imp.read_rows(SourcingImportAccountsIn(section="sales", text="one.com\nwww.two.com\n"))
    assert [(r.company, r.domain) for r in only_domains] == [("", "one.com"), ("", "www.two.com")]


async def test_the_preview_classifies_every_row_and_writes_nothing(api, db_session):
    head = await reviewer(db_session)
    await make_account(db_session, name="Acme Corporation", domain="acme.com")
    got = await api.post(f"{URL}/preview", json=body(text=CSV), headers=head)
    assert got.status_code == 200, got.text
    data = got.json()
    kinds = [line["outcome"] for line in data["lines"]]
    assert kinds == ["existing", "new", "free_mail", "free_mail", "invalid_domain", "invalid_domain", "duplicate_in_list"], data["lines"]
    assert "Acme Corporation" in data["lines"][0]["note"] and data["lines"][0]["domain"] == "acme.com"
    assert (data["will_import"], data["existing"], data["free_mail"], data["invalid"], data["duplicates_in_list"], data["empty"]) == (1, 1, 2, 2, 1, 0)
    assert "Annie" in data["queue"]
    blank = await api.post(f"{URL}/preview", json=body(rows=[{"company": "", "domain": ""}]), headers=head)
    assert blank.json()["lines"][0]["outcome"] == "empty" and blank.json()["empty"] == 1
    assert await db_session.scalar(select(func.count()).select_from(SourcingAccountRecord)) == 0


async def test_a_close_name_is_flagged_and_a_domain_already_in_this_queue_is_skipped(api, db_session):
    head = await reviewer(db_session)
    await make_account(db_session, name="Clarivate Analytics", domain="clarivate.com")
    await api.post(URL, json=body(rows=[{"company": "Queued Co", "domain": "queued.com"}]), headers=head)
    got = await api.post(f"{URL}/preview", json=body(rows=[{"company": "Clarivate", "domain": "clari.io"}, {"company": "Queued Co", "domain": "queued.com"}]), headers=head)
    lines = got.json()["lines"]
    assert [line["outcome"] for line in lines] == ["near_duplicate", "already_queued"] and lines[0]["matched_name"] == "Clarivate Analytics"
    done = await api.post(URL, json=body(rows=[{"company": "Clarivate", "domain": "clari.io"}]), headers=head)
    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "clari.io"))
    assert done.json()["imported"] == 1 and row.possible_duplicate and row.duplicate_of_name == "Clarivate Analytics"


async def test_import_queues_rows_marked_imported_with_who_and_when_and_no_account(api, db_session):
    head = await reviewer(db_session)
    done = await api.post(URL, json=body(text=CSV, filename="list.csv", expected=2), headers=head)
    assert done.status_code == 200, done.text
    assert (done.json()["imported"], done.json()["skipped"]) == (2, 5)
    acme, beta = (await db_session.scalars(select(SourcingAccountRecord).order_by(SourcingAccountRecord.domain))).all()
    assert (acme.domain, acme.company_name, acme.section, acme.status, acme.channel, acme.source_id) == ("acme.com", "Acme, Inc.", "sales", "pending_review", "import", "account_import")
    assert acme.research["imported_by"] == "Annie Reviewer" and acme.research["filename"] == "list.csv" and acme.created_at and "Annie Reviewer" in acme.routing_notes[0]["reason"]
    assert acme.company_id is None and acme.review_loop_state == "none" and beta.domain == "beta.io"
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain IN ('acme.com', 'beta.io')")) == 0
    again = await api.post(URL, json=body(text=CSV), headers=head)
    assert again.json()["imported"] == 0  # a second press adds nothing: both are queued now
    queue = await api.get("/api/v2/sourcing/queue", params={"section": "sales", "motion": "M1"}, headers=head)
    rows = {item["domain"]: item for item in queue.json()["items"]}
    assert rows["acme.com"]["source_label"] == "Imported" and rows["acme.com"]["channel"] == "import"


async def test_the_count_the_person_saw_must_still_be_the_count(api, db_session):
    head = await reviewer(db_session)
    stale = await api.post(URL, json=body(text=CSV, expected=5), headers=head)
    assert stale.status_code == 409
    assert await db_session.scalar(select(func.count()).select_from(SourcingAccountRecord)) == 0


async def test_there_is_no_row_cap_a_3000_row_list_is_imported(api, db_session):
    head = await reviewer(db_session)
    lines = "\n".join(f"Company {i},company{i}.com" for i in range(3000))
    seen = await api.post(f"{URL}/preview", json=body(text="name,domain\n" + lines), headers=head)
    assert seen.status_code == 200 and seen.json()["will_import"] == 3000
    done = await api.post(URL, json=body(text="name,domain\n" + lines, expected=3000), headers=head)
    assert done.status_code == 200 and done.json()["imported"] == 3000
    assert await db_session.scalar(select(func.count()).select_from(SourcingAccountRecord)) == 3000


async def test_the_section_is_where_it_is_imported_and_each_needs_its_own_reviewer(api, db_session):
    sales_head = await reviewer(db_session)
    partner_head = await reviewer(db_session, "review_partner_sourcing", "partner_workspace")
    outsider = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    rows = [{"company": "Shared Co", "domain": "shared.com"}]
    assert (await api.post(URL, json=body("partner", rows=rows), headers=sales_head)).status_code == 403
    assert (await api.post(URL, json=body("sales", rows=rows), headers=partner_head)).status_code == 403
    assert (await api.post(f"{URL}/preview", json=body("sales", rows=rows), headers=outsider)).status_code == 403
    assert (await api.post(URL, json=body("sales", rows=rows), headers=sales_head)).json()["imported"] == 1
    assert (await api.post(URL, json=body("partner", rows=rows), headers=partner_head)).json()["imported"] == 1  # one row per domain per section
    found = {(r.section, r.motion) for r in (await db_session.scalars(select(SourcingAccountRecord))).all()}
    assert found == {("sales", "M1"), ("partner", "M3")}
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    assert (await api.post(f"{URL}/preview", json=body("partner", rows=rows), headers=admin)).status_code == 200


@pytest.mark.parametrize("section", ["sales", "partner"])
async def test_approving_makes_the_account_once_and_continues_as_a_run_sourced_account(api, db_session, section):
    capabilities = ("review_sales_sourcing",) if section == "sales" else ("review_partner_sourcing", "partner_workspace")
    head = await reviewer(db_session, *capabilities)
    await api.post(URL, json=body(section, rows=[{"company": "Newco", "domain": "https://www.newco.com/x"}]), headers=head)
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    first = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)
    assert first.status_code == 200 and first.json()["changed"] == 1, first.text
    status, backlog_at, company_id, reviewed_by = (await db_session.execute(text("SELECT status, backlog_at, company_id, reviewed_by_id FROM sourcing_accounts"))).one()
    assert status == "approved" and backlog_at is not None and company_id is not None and reviewed_by is not None
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 1
    assert await db_session.scalar(text("SELECT name FROM companies WHERE domain = 'newco.com'")) == "Newco"
    again = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)
    assert again.json()["changed"] == 0  # already approved: no second account
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 1


async def test_a_sales_import_does_not_hand_its_queue_tab_to_the_account_as_a_decision(api, db_session):
    head = await reviewer(db_session)
    await api.post(URL, json=body(rows=[{"company": "Newco", "domain": "newco.com"}]), headers=head)
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)
    assert (await db_session.scalar(text("SELECT coalesce(motion, '') FROM companies WHERE domain = 'newco.com'"))) in ("", None)  # no numbers known: left for a person, never a blanket M1
    assert await db_session.scalar(text("SELECT count(*) FROM account_motion_history WHERE to_motion = 'M1'")) == 0


async def test_an_account_made_after_the_preview_is_linked_not_duplicated_on_approval(api, db_session):
    head = await reviewer(db_session)
    await api.post(URL, json=body(rows=[{"company": "Late Co", "domain": "late.com"}]), headers=head)
    existing = await make_account(db_session, name="Late Co", domain="late.com")
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)
    assert await db_session.scalar(text("SELECT company_id FROM sourcing_accounts")) == existing
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'late.com'")) == 1
