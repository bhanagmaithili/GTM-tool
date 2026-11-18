"""E47-3: the new-companies batch: a read-only preview, then a create that must name the count the person saw. they go to the sourcing review queue tagged with the event, no account, owner or rotation turn until the reviewer approves. Nothing is sent."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text, update

from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_events_foundation import NOW, new_event

ROWS = (("Newco", "newco.com"), ("Nodomain", None), ("Dupe", "newco.com"), ("Known", "known.com"))


async def seeded(db_session, workspace: str = "marketing"):
    admin = await make_user(db_session, role="admin")
    event_id = (await new_event(db_session, admin)).id
    await db_session.execute(update(EventRecord).where(EventRecord.id == event_id).values(workspace=workspace))
    await make_account(db_session, name="Known Inc", domain="known.com")
    for index, (name, domain) in enumerate(ROWS):  # one second apart: the list is ordered by when a row was added, so "listed twice" is always the later one
        at = NOW + timedelta(seconds=index)
        db_session.add(EventAccountRecord(event_id=event_id, raw_name=name, raw_domain=domain, review_state="approved", source="import", workspace=workspace, created_at=at, updated_at=at))
    await db_session.commit()
    return admin, event_id


async def test_the_preview_leaves_out_no_domain_known_domains_and_repeats_and_makes_nothing(api, db_session):
    admin, event_id = await seeded(db_session)
    head = {**bearer(token_for(admin, "admin")), "X-Workspace": "marketing"}
    body = (await api.get(f"/api/v2/events/{event_id}/accounts/new-companies", headers=head)).json()
    assert (body["will_create"], body["skipped"]) == (1, 3) and "Annie" in body["queue"]
    notes = {i["name"]: i["note"] for i in body["items"] if i["note"]}
    assert notes["Nodomain"].startswith("No domain") and notes["Dupe"] == "Listed twice." and notes["Known"].startswith("An account with this domain")
    assert await db_session.scalar(text("SELECT count(*) FROM sourcing_accounts")) == 0  # a preview writes nothing


async def test_sending_needs_the_count_the_person_saw_and_queues_each_once_with_no_account_owner_or_rotation(api, db_session):
    admin, event_id = await seeded(db_session)
    head = {**bearer(token_for(admin, "admin")), "X-Workspace": "marketing"}
    url = f"/api/v2/events/{event_id}/accounts/new-companies"
    assert (await api.post(f"{url}?expected=5", headers=head)).status_code == 409  # the list is not the one that was previewed
    assert await db_session.scalar(text("SELECT count(*) FROM sourcing_accounts")) == 0
    made = await api.post(f"{url}?expected=1", headers=head)
    assert made.status_code == 200 and made.json()["created"] == 1, made.text
    row = (await db_session.scalars(select(SourcingAccountRecord))).one()
    assert (row.section, row.status, row.channel, row.domain) == ("sales", "agency_review", "event", "newco.com")
    assert row.source_id == f"event:{event_id}" and row.research["event"] and "Event:" in row.routing_notes[0]["reason"]
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 0  # no account until the reviewer approves
    assert await db_session.scalar(text("SELECT count(*) FROM event_accounts WHERE owner_ae_id IS NOT NULL OR owner_sdr_id IS NOT NULL")) == 0
    again = await api.post(f"{url}?expected=0", headers=head)
    assert again.status_code == 200 and again.json()["created"] == 0  # a second press sends nothing more (the domain is queued)


async def test_only_admin_level_roles_may_send_an_ae_sdr_or_marketing_person_may_not(api, db_session):
    admin, event_id = await seeded(db_session, workspace="sales")
    url = f"/api/v2/events/{event_id}/accounts/new-companies"
    for role, allowed in (("ae", False), ("sdr", False), ("marketing", False), ("sales_head", True)):  # the sales head is admin-level
        user = await make_user(db_session, role=role)
        got = await api.get(url, headers=bearer(token_for(user, role)))
        assert (got.status_code == 200) is allowed, (role, got.status_code)


async def test_a_partnerships_event_goes_to_the_partner_queue_as_pending_review(api, db_session):
    admin, event_id = await seeded(db_session, workspace="partner")
    head = {**bearer(token_for(admin, "admin")), "X-Workspace": "partner"}
    made = await api.post(f"/api/v2/events/{event_id}/accounts/new-companies?expected=1", headers=head)
    assert made.status_code == 200, made.text
    row = (await db_session.scalars(select(SourcingAccountRecord))).one()
    assert (row.section, row.status, row.motion) == ("partner", "pending_review", "M3")


async def test_approving_an_event_row_makes_the_account_links_the_event_list_and_starts_the_backlog_flow(api, db_session):
    admin, event_id = await seeded(db_session)
    head = {**bearer(token_for(admin, "admin")), "X-Workspace": "marketing"}
    await api.post(f"/api/v2/events/{event_id}/accounts/new-companies?expected=1", headers=head)
    row_id = (await db_session.scalars(select(SourcingAccountRecord.id))).one()
    done = await api.post("/api/v2/sourcing/queue/approve", json={"ids": [str(row_id)]}, headers=bearer(token_for(admin, "admin")))
    assert done.status_code == 200, done.text
    status, company_id = (await db_session.execute(text("SELECT status, company_id FROM sourcing_accounts"))).one()
    assert status == "approved" and company_id is not None
    listed = await db_session.scalar(text("SELECT account_id FROM event_accounts WHERE raw_domain = 'newco.com' AND raw_name = 'Newco'"))
    assert listed == company_id
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 1


def test_the_capability_has_no_default_roles_so_only_admins_or_a_granted_person_press_it():
    from gtm.platform.identity import CAPABILITIES, resolve_role

    assert "make_event_accounts" in CAPABILITIES
    for role in ("ae", "sdr", "marketing"):  # the sales head is admin-level, so every capability comes with the role
        assert "make_event_accounts" not in resolve_role(role, None)
    assert "approve_event_accounts" not in resolve_role("ae", None)
