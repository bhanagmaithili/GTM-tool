"""The Prospects redesign's rules: seniority on automatic starts, reviewing in bulk, looking up what's missing, the list's new filters and counts, thin people from deals, and filling roles from titles."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select

from app.models.deal import Deal
from app.services import deal_linker
from gtm.modules.migration import titles
from gtm.modules.prospect_runs import batches
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import rules
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.tools import fill_roles_from_titles
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_prospect_runs import set_slot

NOW = datetime(2026, 11, 2, 12, 0)


async def _ids(api, token, query):
    body = (await api.get(f"/api/v2/prospects?tz=UTC&origin=all&limit=200&{query}", headers=bearer(token))).json()
    return {item["id"] for item in body["items"]}


def test_seniority_decides_what_starts_by_itself():
    class Person:
        title = "VP Professional Services"
        buying_role = None

    assert rules.senior_enough(Person)
    Person.title = "Senior Customer Success Specialist"
    assert not rules.senior_enough(Person)
    Person.buying_role = "champion"
    assert rules.senior_enough(Person), "a tagged champion counts"
    assert titles.director_or_above("Director, Delivery") and not titles.director_or_above("Consultant")


async def test_a_rep_can_add_someone_junior_and_automatic_can_not(db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Acme", domain="acme.com", sdr_id=rep)
    junior = await make_prospect(db_session, account, email="j@acme.com", title="Consultant", sdr_id=rep)
    senior = await make_prospect(db_session, account, email="s@acme.com", title="VP Services", sdr_id=rep)
    await db_session.commit()
    settings: dict = {}

    by_hand = {c.prospect_id: c for c in await rules.checks(db_session, actor_id=rep, is_admin=False, prospect_ids=[junior, senior], emails=False, settings=settings, reviewed=True)}
    assert by_hand[junior].ok and "Below Director" in (by_hand[junior].note or "")
    assert by_hand[senior].ok and by_hand[senior].note is None

    automatic = {c.prospect_id: c for c in await rules.checks(db_session, actor_id=rep, is_admin=False, prospect_ids=[junior, senior], emails=False, settings=settings, reviewed=True, automatic=True)}
    assert not automatic[junior].ok and "Below Director" in (automatic[junior].reason or "")
    assert automatic[senior].ok


async def test_review_in_bulk_goes_by_the_same_rule_and_counts_who_it_skipped(db_session, api):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Acme", domain="acme.com", sdr_id=sdr)  # spec 51.4: the account's AE decides, its SDR when there's no AE
    unowned = await make_account(db_session, name="Unowned", domain="unowned.com")
    mine = await make_prospect(db_session, account, email="a@acme.com", prospect_status="pending_review", sdr_id=sdr)
    theirs = await make_prospect(db_session, unowned, email="b@unowned.com", prospect_status="pending_review", sdr_id=sdr)
    stopped = await make_prospect(db_session, account, email="c@acme.com", prospect_status="pending_review", sdr_id=sdr, do_not_contact=True)
    await db_session.commit()
    done = await api.post("/api/v2/prospects/review", json={"ids": [str(mine), str(theirs), str(stopped), str(uuid.uuid4())], "decision": "approve"}, headers=bearer(token_for(sdr, "sdr")))
    assert done.status_code == 200 and done.json() == {"updated": 1, "skipped": 3}
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, mine)).prospect_status == "ready"
    assert (await db_session.get(ProspectRecord, theirs)).prospect_status == "pending_review"
    refused = await api.post("/api/v2/prospects/review", json={"ids": [str(mine)], "decision": "replace"}, headers=bearer(token_for(sdr, "sdr")))
    assert refused.status_code == 422, "replace spends credits, so it's one person at a time"


async def test_a_bulk_lookup_is_for_reviewers_small_and_leaves_phones_out(db_session, api):
    await set_slot(db_session)
    admin = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Acme", domain="acme.com")
    needs_linkedin = await make_prospect(db_session, account, email="a@acme.com", title="VP Services", phone=None, linkedin_url=None)
    has_all = await make_prospect(db_session, account, email="b@acme.com", title="VP Services", phone=None, linkedin_url="https://linkedin.com/in/b")
    await make_prospect(db_session, account, email="c@acme.com", linkedin_url=None)
    stopped = await make_prospect(db_session, account, email="d@acme.com", linkedin_url=None, do_not_contact=True)
    await db_session.commit()
    body = {"ids": [str(needs_linkedin), str(has_all), str(stopped)]}

    assert (await api.post("/api/v2/prospects/fix-contacts", json=body, headers=bearer(token_for(rep, "sdr")))).status_code == 403
    assert (await api.post("/api/v2/prospects/fix-contacts", json={"ids": [str(uuid.uuid4()) for _ in range(51)]}, headers=bearer(token_for(admin, "admin")))).status_code == 422
    assert (await api.post("/api/v2/prospects/fix-contacts", json={"ids": [str(has_all)]}, headers=bearer(token_for(admin, "admin")))).json()["queued"] is False

    done = await api.post("/api/v2/prospects/fix-contacts", json=body, headers=bearer(token_for(admin, "admin")))
    assert done.status_code == 202 and done.json()["queued"] is True and "No phone numbers" in done.json()["detail"]

    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["migration_job"].astext == "needs_data"))
    assert run is not None and run.request["only_contacts"] == [str(needs_linkedin)]
    payload = await batches.build(db_session, run, NOW)
    listed = payload["accounts"][0]["contacts"]
    assert [person["contact_id"] for person in listed] == [str(needs_linkedin)] and listed[0]["missing"] == ["linkedin_url"], "no phone, though they're a VP with none, and only who was asked for"


async def test_the_lists_new_filters_counts_and_sort(db_session, api):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin, "admin")
    account = await make_account(db_session, name="Filters", domain="filters.com")
    full = await make_prospect(db_session, account, email="full@filters.com", title="VP", phone="+15550100", linkedin_url="https://linkedin.com/in/full", prospect_status="pending_review")
    bare = await make_prospect(db_session, account, email=None, title=None, phone=None, linkedin_url=None)
    await make_prospect(db_session, account, email=None, title=None, do_not_contact=True)
    left = await make_prospect(db_session, account, email="left@filters.com", title="VP", linkedin_url="https://linkedin.com/in/left", email_status="elsewhere")
    await add_activity(db_session, contact_id=full, type="call", created_at=NOW)
    await db_session.commit()
    scope = f"account_id={account}"

    assert await _ids(api, token, f"{scope}&phone=has") == {str(full)}
    assert str(bare) in await _ids(api, token, f"{scope}&phone=missing")
    assert await _ids(api, token, f"{scope}&needs_data=true") == {str(bare)}, "someone marked do not contact isn't worth a lookup"
    assert await _ids(api, token, f"{scope}&email=elsewhere") == {str(left)}

    newest_touch_last = (await api.get(f"/api/v2/prospects?tz=UTC&{scope}&sort=touched_asc&limit=50", headers=bearer(token))).json()["items"]
    assert newest_touch_last[-1]["id"] == str(full), "never touched comes first"

    summary = (await api.get(f"/api/v2/prospects/summary?tz=UTC&{scope}", headers=bearer(token))).json()
    assert summary["waiting_review"] == 1 and summary["in_campaign"] == 0


async def test_new_people_from_a_deals_emails_and_meetings_join_whoever_works_the_account(db_session):
    ae = await make_user(db_session, role="ae")
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Linked", domain="linked.com", assigned_to_id=ae, sdr_id=sdr)
    deal_id = await make_deal(db_session, account)
    other_deal = await make_deal(db_session, account, name="Older deal")
    await insert_row(db_session, "meetings", title="Old call", company_id=account, deal_id=other_deal, status="completed", meeting_type="discovery", manually_linked=False, created_at=NOW, updated_at=NOW, attendees=[{"email": "jknoesen@linked.com", "name": "Jo Knoesen", "title": "Director, Delivery"}])
    await add_activity(db_session, deal_id=deal_id, type="email", email_from="jknoesen@linked.com", email_to="solo@linked.com")
    await db_session.commit()

    deal = await db_session.get(Deal, deal_id)
    made = await deal_linker.reconcile_deal_stakeholders(db_session, deal, internal_domains=set())
    await db_session.commit()
    assert made["created"] == 2
    db_session.expire_all()
    people = {p.email: p for p in (await db_session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == account))).all()}
    named = people["jknoesen@linked.com"]
    assert (named.first_name, named.last_name, named.title) == ("Jo", "Knoesen", "Director, Delivery"), "the calendar has their real name, even on another deal's meeting"
    assert (named.assigned_to_id, named.sdr_id, named.source) == (ae, sdr, deal_linker.DEAL_PARTICIPANT)
    assert people["solo@linked.com"].prospect_status is None, "so no campaign draft starts on them"


async def test_filling_roles_from_titles_changes_nothing_until_told_and_never_replaces_one(db_session):
    account = await make_account(db_session, name="Roles", domain="roles.com")
    empty = await make_prospect(db_session, account, email="a@roles.com", title="VP Professional Services", buying_role=None)
    has_one = await make_prospect(db_session, account, email="b@roles.com", title="VP Professional Services", buying_role="signer")
    no_title = await make_prospect(db_session, account, email="c@roles.com", title=None, buying_role=None)
    marketing = await make_prospect(db_session, account, email="d@roles.com", title="VP Professional Services", buying_role=None, lead_origin="marketing")
    await db_session.commit()

    dry = await fill_roles_from_titles.fill(db_session, apply=False, now=NOW)
    assert dry["economic_buyer"] >= 1
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, empty)).buying_role is None

    await fill_roles_from_titles.fill(db_session, apply=True, now=NOW + timedelta(minutes=1))
    db_session.expire_all()
    filled = await db_session.get(ProspectRecord, empty)
    assert filled.buying_role == "economic_buyer"
    assert filled.enrichment_data["_provenance"]["buying_role"]["source"] == "title_rule", "so prospecting's answer can replace it"
    assert (await db_session.get(ProspectRecord, has_one)).buying_role == "signer"
    assert (await db_session.get(ProspectRecord, no_title)).buying_role is None
    assert (await db_session.get(ProspectRecord, marketing)).buying_role is None, "only the default Sales list"
