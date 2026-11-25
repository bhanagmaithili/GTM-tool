"""Account import with an AE and an SDR per company (Rakesh, 25 Nov 2026): checked in the preview, kept on the review row, and applied when a reviewer approves it."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.sourcing import import_accounts as imp
from gtm.modules.sourcing.import_schemas import SourcingImportAccountsIn
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_sourcing_import import URL, body, reviewer

pytestmark = pytest.mark.asyncio


def test_the_reader_finds_the_ae_and_sdr_columns_by_their_usual_names():
    rows = imp.read_rows(SourcingImportAccountsIn(section="sales", text="Company,Domain,AE Email,SDR\nOne,one.com,ada@beacon.li,sam@beacon.li\nTwo,two.com,,\n"))
    assert [(r.company, r.ae, r.sdr) for r in rows] == [("One", "ada@beacon.li", "sam@beacon.li"), ("Two", "", "")]
    partner = imp.read_rows(SourcingImportAccountsIn(section="partner", text="Account,Website,Partner AE,Partner SDR\nOne,one.com,ada@beacon.li,sam@beacon.li"))
    assert (partner[0].ae, partner[0].sdr) == ("ada@beacon.li", "sam@beacon.li")
    assert [(r.ae, r.sdr) for r in imp.read_rows(SourcingImportAccountsIn(section="sales", text="One\tone.com"))] == [("", "")]  # a list with no header names no owners


async def _team(session):
    ae = await make_user(session, role="ae", name="Ada AE", email="ada.ae@beacon.test")
    sdr = await make_user(session, role="sdr", name="Sam SDR", email="sam.sdr@beacon.test")
    return ae, sdr


async def test_the_preview_names_the_owners_it_will_use_and_says_why_it_cannot_use_one(api, db_session):
    head = await reviewer(db_session)
    await _team(db_session)
    csv = "Company,Domain,AE,SDR\nOne,one.com,ada.ae@beacon.test,Sam SDR\nTwo,two.com,nobody@beacon.test,sam.sdr@beacon.test\nThree,three.com,sam.sdr@beacon.test,\nFour,four.com,,\n"
    data = (await api.post(f"{URL}/preview", json=body(text=csv), headers=head)).json()
    one, two, three, four = data["lines"]
    assert (one["ae"], one["sdr"], one["note"]) == ("Ada AE", "Sam SDR", None)  # an email or a full name both find them
    assert (two["ae"], two["sdr"]) == ("", "Sam SDR") and "Imported without AE" in two["note"] and "nobody@beacon.test isn't a user here" in two["note"]
    assert three["ae"] == "" and "Sam SDR can't be an AE" in three["note"]
    assert (four["ae"], four["sdr"]) == ("", "") and data["will_import"] == 4 and data["with_owners"] == 2  # the two rows with an owner that can be used (the third named an AE who can not be one)


async def test_a_partner_import_takes_owners_who_work_in_partnerships_only(api, db_session):
    head = await reviewer(db_session, "review_partner_sourcing", "partner_workspace")
    ae, sdr = await _team(db_session)
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": ae})
    csv = "Company,Domain,Partner AE,Partner SDR\nOne,one.com,ada.ae@beacon.test,sam.sdr@beacon.test\n"
    line = (await api.post(f"{URL}/preview", json=body("partner", text=csv), headers=head)).json()["lines"][0]
    assert (line["ae"], line["sdr"]) == ("Ada AE", "") and "Sam SDR doesn't work in Partnerships" in line["note"]


async def test_the_import_keeps_the_owners_on_the_review_row_and_says_so_to_the_reviewer(api, db_session):
    head = await reviewer(db_session)
    ae, sdr = await _team(db_session)
    csv = "Company,Domain,AE,SDR\nOne,one.com,ada.ae@beacon.test,sam.sdr@beacon.test\n"
    assert (await api.post(URL, json=body(text=csv, expected=1), headers=head)).json()["imported"] == 1
    row = (await db_session.scalars(select(SourcingAccountRecord))).one()
    assert row.assigned_sdr_id == sdr and row.assigned_ae_id is None and row.research["import_ae_id"] == str(ae)
    assert "Owners from the file: AE Ada AE and SDR Sam SDR" in row.routing_notes[0]["reason"] and row.status == "pending_review"


async def test_approving_puts_the_account_with_the_ae_and_sdr_the_file_named(api, db_session):
    head = await reviewer(db_session)
    ae, sdr = await _team(db_session)
    await api.post(URL, json=body(text="Company,Domain,AE,SDR\nOne,one.com,ada.ae@beacon.test,sam.sdr@beacon.test\nTwo,two.com,,\n"), headers=head)
    rows = {r.domain: r.id for r in (await db_session.scalars(select(SourcingAccountRecord))).all()}
    done = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(rows["one.com"]), str(rows["two.com"])]}, headers=head)
    assert done.status_code == 200 and done.json()["changed"] == 2, done.text
    db_session.expire_all()
    one, two = (await db_session.get(SourcingAccountRecord, rows["one.com"])), (await db_session.get(SourcingAccountRecord, rows["two.com"]))
    assert (one.status, one.assigned_ae_id, one.assigned_sdr_id) == ("assigned", ae, sdr)
    assert one.company_id is not None and one.assign_synced_at is None  # the account exists; Sales' own sync writes its owner on the next tick, as for any assignment
    assert (two.status, two.assigned_ae_id) == ("approved", None)  # no owner in the file: it waits in the backlog as before


async def test_an_ae_who_can_no_longer_be_used_leaves_the_row_in_the_backlog_with_a_note(api, db_session):
    head = await reviewer(db_session)
    ae, sdr = await _team(db_session)
    await api.post(URL, json=body(text="Company,Domain,AE,SDR\nOne,one.com,ada.ae@beacon.test,sam.sdr@beacon.test\n"), headers=head)
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": ae})  # left between the import and the approval
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    done = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)
    assert done.status_code == 200 and done.json()["changed"] == 1
    db_session.expire_all()
    row = await db_session.get(SourcingAccountRecord, row_id)
    assert (row.status, row.assigned_ae_id, row.assigned_sdr_id) == ("approved", None, sdr)
    assert "The AE from the import file wasn't applied" in row.routing_notes[-1]["reason"]


async def test_approving_a_partner_import_gives_the_partner_account_its_own_ae_and_sdr(api, db_session):
    head = await reviewer(db_session, "review_partner_sourcing", "partner_workspace")
    ae, sdr = await _team(db_session)
    for who in (ae, sdr):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": who})
    csv = "Company,Domain,Partner AE,Partner SDR\nInfosys,infosys-test.com,ada.ae@beacon.test,sam.sdr@beacon.test\n"
    assert (await api.post(URL, json=body("partner", text=csv), headers=head)).json()["imported"] == 1
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    assert (await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=head)).json()["changed"] == 1
    db_session.expire_all()
    row = await db_session.get(SourcingAccountRecord, row_id)
    assert (row.status, row.assigned_ae_id, row.assigned_sdr_id) == ("assigned", ae, sdr)
    owners = (await db_session.execute(text("SELECT ae_id, sdr_id FROM company_workspace WHERE company_id = :c AND workspace = 'partner'"), {"c": row.company_id})).one()
    assert (owners.ae_id, owners.sdr_id) == (ae, sdr)  # Partnerships' own owners, written at once
