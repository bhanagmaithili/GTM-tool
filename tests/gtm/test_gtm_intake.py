"""Inbound leads: senders post with a key, leads wait in the inbox matched to the CRM, and marketing decides."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _key(api, admin: str, channel: str = "other:Website", name: str = "Website forms") -> dict:
    made = await api.post("/api/v2/intake/keys", json={"name": name, "channel": channel}, headers=bearer(admin))
    assert made.status_code == 201, made.text
    return made.json()


async def test_a_sender_posts_leads_with_its_key_and_retries_and_tests_are_kept_apart(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = (await _key(api, admin))["key"]
    send = {"X-Beacon-Key": key}

    one = await api.post("/api/v2/intake/leads", json={"name": "Ada Lovelace", "email": "Ada@Northwind.example", "company": "Northwind", "form": "Demo request",
                                                        "external_id": "sub-1", "utm_campaign": "q4"}, headers=send)  # fmt: skip
    again = await api.post("/api/v2/intake/leads", json={"email": "ada@northwind.example", "external_id": "sub-1"}, headers=send)
    batch = await api.post("/api/v2/intake/leads", json={"leads": [
        {"email": "ada@northwind.example", "external_id": "sub-2"},  # the same person, still waiting
        {"email": "tester@beacon.li", "name": "QA Test"},  # the workspace's own domain
        {"first_name": "Grace", "last_name": "Hopper", "company": "Harbor"},  # no email, but a name and a company
        {"title": "CFO"},  # nothing to go on
        {"email": "lin@gmail.com", "name": "Lin"},  # free mail is no company domain
    ]}, headers=send)  # fmt: skip

    assert (one.status_code, one.json()["pending"]) == (202, 1)
    assert again.json()["duplicates"] == 1 and again.json()["pending"] == 0
    assert {k: batch.json()[k] for k in ("received", "pending", "duplicates", "tests")} == {"received": 5, "pending": 2, "duplicates": 1, "tests": 1}
    assert batch.json()["errors"] == [{"index": 3, "message": "A lead needs an email, or a name and a company."}]

    inbox = (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()
    ada = next(item for item in inbox["items"] if item["email"] == "ada@northwind.example")
    lin = next(item for item in inbox["items"] if item["email"] == "lin@gmail.com")
    assert (ada["first_name"], ada["last_name"], ada["domain"], ada["form"], ada["sender"]) == ("Ada", "Lovelace", "northwind.example", "Demo request", "Website forms")
    assert ada["channel"] == "other:Website" and ada["channel_label"] == "Other · Website" and lin["domain"] is None
    assert inbox["counts"] == {"pending": 3, "test": 1}


async def test_without_a_working_key_nothing_gets_in(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    made = await _key(api, admin)

    assert (await api.post("/api/v2/intake/leads", json={"email": "a@b.example"})).status_code == 401
    assert (await api.post("/api/v2/intake/leads", json={"email": "a@b.example"}, headers={"X-Beacon-Key": "bk_wrong"})).status_code == 401
    assert (await api.delete(f"/api/v2/intake/keys/{made['id']}", headers=bearer(admin))).status_code == 204
    revoked = await api.post("/api/v2/intake/leads", json={"email": "a@b.example"}, headers={"Authorization": f"Bearer {made['key']}"})
    assert revoked.status_code == 401 and "isn't valid" in revoked.text


async def test_the_inbox_matches_leads_to_the_crm_and_marketing_decides(api, db_session):
    owner = await make_user(db_session, role="ae", name="Jacob Owner")
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    prospect = await make_prospect(db_session, account, first_name="Kofi", last_name="Delgado", email="kofi@northwind.example")
    key = (await _key(api, admin))["key"]
    await api.post("/api/v2/intake/leads", json={"leads": [{"email": "kofi@northwind.example"}, {"email": "new@northwind.example", "name": "Nina New"}]},
                   headers={"X-Beacon-Key": key})  # fmt: skip

    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(ae))).json()["items"]}
    assert items["kofi@northwind.example"]["prospect"]["id"] == str(prospect)
    assert items["new@northwind.example"]["account"] == {"id": str(account), "name": "Northwind", "owner": "Jacob Owner", "marketing": False}

    nina = items["new@northwind.example"]["id"]
    refused = await api.post(f"/api/v2/intake/leads/{nina}/decision", json={"status": "rejected"}, headers=bearer(ae))
    accepted = await api.post(f"/api/v2/intake/leads/{nina}/decision", json={"status": "accepted", "account_id": str(account), "prospect_id": str(prospect)},
                              headers=bearer(admin))  # fmt: skip
    kofi = items["kofi@northwind.example"]["id"]
    await api.post(f"/api/v2/intake/leads/{kofi}/decision", json={"status": "duplicate", "reason": "Already a prospect"}, headers=bearer(admin))

    assert refused.status_code == 403 and accepted.status_code == 204
    done = (await api.get("/api/v2/intake/leads", params={"status": "all"}, headers=bearer(admin))).json()
    statuses = {i["email"]: (i["status"], i["reason"], i["decided_by"] is not None) for i in done["items"]}
    assert statuses == {"new@northwind.example": ("accepted", None, True), "kofi@northwind.example": ("duplicate", "Already a prospect", True)}
    assert done["counts"] == {"accepted": 1, "duplicate": 1}


async def test_an_event_list_is_imported_into_the_inbox_under_the_event(api, db_session):
    importer = await make_user(db_session, role="marketing", name="Mia Marketing")
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    rows = [{"email": "cfo@harbor.example", "name": "Cara Fox", "company": "Harbor"}, {"email": "bad-address"}]

    blocked = await api.post("/api/v2/intake/import", json={"form": "HR Tech Summit 2026", "rows": rows}, headers=bearer(token_for(importer, "marketing")))
    result = await api.post("/api/v2/intake/import", json={"form": "HR Tech Summit 2026", "rows": rows}, headers=bearer(admin))

    assert blocked.status_code == 403
    assert result.json()["pending"] == 1 and result.json()["errors"] == [{"index": 1, "message": "bad-address isn't an email address."}]
    lead = (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"][0]
    assert (lead["source"], lead["form"], lead["channel"], lead["channel_label"]) == ("import", "HR Tech Summit 2026", "events:HR Tech Summit 2026", "Events · HR Tech Summit 2026")


async def test_keys_are_for_admins_shown_once_and_filed_under_a_real_source(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")

    linkedin = await _key(api, admin, channel="LinkedIn Ads", name="LinkedIn Lead Gen")
    wrong = await api.post("/api/v2/intake/keys", json={"name": "x", "channel": "Billboards"}, headers=bearer(admin))
    listed = (await api.get("/api/v2/intake/keys", headers=bearer(admin))).json()

    assert linkedin["channel"] == "linkedin_ads" and linkedin["key"].startswith("bk_") and linkedin["prefix"] == linkedin["key"][:10]
    assert wrong.status_code == 422 and "key" not in listed[0] and listed[0]["channel_label"] == "LinkedIn Ads"
    assert (await api.get("/api/v2/intake/keys", headers=bearer(ae))).status_code == 403


async def test_a_lead_keeps_its_history_in_order_and_the_inbox_filters_by_company_designation_and_date(api, db_session):
    admin_id = await make_user(db_session, role="admin", name="Annie Admin")
    admin = token_for(admin_id, "admin")
    key = (await _key(api, admin))["key"]
    await api.post("/api/v2/intake/leads", json={"leads": [
        {"email": "cfo@northwind.example", "name": "Cy Foe", "company": "Northwind", "title": "CFO", "form": "Demo"},
        {"email": "dev@harbor.example", "name": "Dee Vee", "company": "Harbor", "title": "Developer", "form": "Demo"},
    ]}, headers={"X-Beacon-Key": key})
    inbox = (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()
    cfo = next(item for item in inbox["items"] if item["email"] == "cfo@northwind.example")
    assert (await api.post(f"/api/v2/intake/leads/{cfo['id']}/decision", json={"status": "rejected", "reason": "Student"}, headers=bearer(admin))).status_code == 204
    assert (await api.post(f"/api/v2/intake/leads/{cfo['id']}/decision", json={"status": "pending"}, headers=bearer(admin))).status_code == 204
    events = (await api.get(f"/api/v2/intake/leads/{cfo['id']}/history", headers=bearer(admin))).json()
    assert [event["kind"] for event in events] == ["arrived", "rejected", "reopened"]
    assert events[0]["summary"].startswith("Arrived from the form Demo") and events[1]["by"] == "Annie Admin" and events[1]["summary"] == "Rejected: Student"
    assert (await api.get("/api/v2/intake/leads/00000000-0000-0000-0000-000000000000/history", headers=bearer(admin))).status_code == 404

    def found(**params):
        return api.get("/api/v2/intake/leads", params=params, headers=bearer(admin))

    assert [item["email"] for item in (await found(company="north")).json()["items"]] == ["cfo@northwind.example"]
    assert [item["email"] for item in (await found(company="harbor.ex")).json()["items"]] == ["dev@harbor.example"]
    assert [item["email"] for item in (await found(designation="cfo")).json()["items"]] == ["cfo@northwind.example"]
    assert (await found(date_from="2999-01-01")).json()["items"] == []
    assert len((await found(date_from="2000-01-01", date_to="2999-01-01")).json()["items"]) == 2
    assert (await found(date_to="2000-01-01")).json()["counts"] == {}
    assert (await found(status="not_a_fit")).status_code == 200


async def test_a_history_line_that_cannot_be_written_never_loses_a_lead_or_a_decision(api, db_session, monkeypatch):
    from gtm.modules.intake import activity
    from gtm.modules.intake.models import InboundLeadRecord
    from sqlalchemy import func, select

    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = (await _key(api, admin))["key"]

    def broken(*args, **kwargs):
        raise RuntimeError("history is down")

    monkeypatch.setattr(activity, "add", broken)
    sent = await api.post("/api/v2/intake/leads", json={"email": "cy@northwind.example", "name": "Cy Foe", "company": "Northwind"}, headers={"X-Beacon-Key": key})
    assert sent.status_code == 202 and sent.json()["pending"] == 1
    assert await db_session.scalar(select(func.count()).select_from(InboundLeadRecord).where(InboundLeadRecord.email == "cy@northwind.example")) == 1
    lead = (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"][0]
    decided = await api.post(f"/api/v2/intake/leads/{lead['id']}/decision", json={"status": "rejected", "reason": "Spam"}, headers=bearer(admin))
    assert decided.status_code == 204
    assert (await api.get("/api/v2/intake/leads", params={"status": "rejected"}, headers=bearer(admin))).json()["total"] == 1


async def test_an_imported_lead_with_no_form_or_channel_is_stored_and_its_history_still_says_where_it_came_from(db_session):
    from gtm.modules.intake import activity, service
    from gtm.modules.intake.schemas import LeadIn

    admin = await make_user(db_session, role="admin")
    result = await service.receive(db_session, [LeadIn(email="cy@northwind.example", name="Cy Foe", company="Northwind")], imported_by=admin)
    assert result.pending == 1 and not result.errors
    events = await activity.history(db_session, result.ids[0])
    assert [event.kind for event in events] == ["arrived"] and events[0].summary == "Arrived from an imported list"


async def test_wording_a_history_line_can_fail_too_and_the_lead_is_still_saved(db_session, monkeypatch):
    from gtm.modules.intake import service
    from gtm.modules.intake.schemas import LeadIn

    def broken(record):
        raise TypeError("cannot word this")

    monkeypatch.setattr(service, "_origin", broken)
    admin = await make_user(db_session, role="admin")
    result = await service.receive(db_session, [LeadIn(email="cy@northwind.example", name="Cy Foe", company="Northwind")], imported_by=admin)
    assert result.pending == 1 and len(result.ids) == 1


async def test_a_person_adds_one_lead_by_hand_and_the_same_person_is_opened_not_added_twice(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    head = bearer(admin)
    made = await api.post("/api/v2/intake/leads/add", json={"email": "Ada@Northwind.example", "first_name": "Ada", "company": "Northwind",
                                                             "linkedin_url": "linkedin.com/in/Ada-L/?utm=1"}, headers=head)  # fmt: skip
    assert made.status_code == 200 and made.json()["existing"] is False
    lead = next(item for item in (await api.get("/api/v2/intake/leads", headers=head)).json()["items"] if item["id"] == made.json()["id"])
    assert (lead["status"], lead["form"], lead["email"], lead["linkedin_url"], lead["channel"]) == ("pending", "Added by hand", "ada@northwind.example", "https://www.linkedin.com/in/ada-l", "other:Added by hand")
    history = (await api.get(f"/api/v2/intake/leads/{lead['id']}/history", headers=head)).json()
    assert history[0]["kind"] == "arrived" and history[0]["summary"] == "Arrived from Added by hand" and history[0]["by"]

    same_email = await api.post("/api/v2/intake/leads/add", json={"email": "ADA@northwind.example", "first_name": "Ada"}, headers=head)
    same_profile = await api.post("/api/v2/intake/leads/add", json={"email": "other@elsewhere.example", "first_name": "Ada", "linkedin_url": "https://www.linkedin.com/in/ada-l"}, headers=head)
    assert same_email.json() == {"id": made.json()["id"], "existing": True, "status": "pending"} and same_profile.json()["id"] == made.json()["id"]
    assert (await api.get("/api/v2/intake/leads", headers=head)).json()["counts"] == {"pending": 1}


async def test_adding_a_lead_by_hand_needs_an_email_and_a_name_and_a_real_profile_link(api, db_session):
    head = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    for body in ({"first_name": "Ada"}, {"email": "ada@northwind.example"}, {"email": "ada@northwind.example", "first_name": "Ada", "linkedin_url": "https://example.com/ada"}, {"email": "nope", "first_name": "Ada"}):
        assert (await api.post("/api/v2/intake/leads/add", json=body, headers=head)).status_code == 422
    assert (await api.get("/api/v2/intake/leads", headers=head)).json()["counts"] == {}
    rep = bearer(token_for(await make_user(db_session, role="rep"), "rep"))
    assert (await api.post("/api/v2/intake/leads/add", json={"email": "a@b.example", "first_name": "A"}, headers=rep)).status_code == 403
