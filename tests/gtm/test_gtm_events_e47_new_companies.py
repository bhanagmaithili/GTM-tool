"""E47-3: the new-companies batch: a read-only preview, then a create that must name the count the person saw. Marketing only. Nothing is sent."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text, update

from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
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
    assert (body["will_create"], body["skipped"]) == (1, 3)
    notes = {i["name"]: i["note"] for i in body["items"] if i["note"]}
    assert notes["Nodomain"].startswith("No domain") and notes["Dupe"] == "Listed twice." and notes["Known"].startswith("An account with this domain")
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 0  # a preview makes nothing


async def test_make_accounts_needs_the_count_the_person_saw_and_makes_each_once(api, db_session):
    admin, event_id = await seeded(db_session)
    head = {**bearer(token_for(admin, "admin")), "X-Workspace": "marketing"}
    url = f"/api/v2/events/{event_id}/accounts/new-companies"
    assert (await api.post(f"{url}?expected=5", headers=head)).status_code == 409  # the list is not the one that was previewed
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 0
    made = await api.post(f"{url}?expected=1", headers=head)
    assert made.status_code == 200 and made.json()["created"] == 1, made.text
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 1
    again = await api.post(f"{url}?expected=0", headers=head)
    assert again.status_code == 200 and again.json()["created"] == 0  # a second press makes nothing more


async def test_it_is_a_marketing_step_only(api, db_session):
    admin, event_id = await seeded(db_session, workspace="sales")
    sales = {**bearer(token_for(admin, "admin"))}
    refused = await api.post(f"/api/v2/events/{event_id}/accounts/new-companies?expected=1", headers=sales)
    assert refused.status_code in (403, 404, 422)
    assert await db_session.scalar(text("SELECT count(*) FROM companies WHERE domain = 'newco.com'")) == 0
