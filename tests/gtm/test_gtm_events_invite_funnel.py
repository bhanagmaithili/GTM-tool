"""Lane 2 row 31, Event invites: the funnel read beside an event's invites (invited, replied, registered, attended) and the personal-invite tasks. Read only; a stage nothing reads says so. Marketing only."""
from __future__ import annotations

import pytest
from sqlalchemy import update

from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import insert_row
from tests.gtm.test_gtm_events_accounts import NOW, make_event, who
from tests.gtm.test_gtm_events_invite_tasks import stage


def stages(body):
    return {s["key"]: s for s in body["stages"]}


async def test_an_event_with_nothing_started_reads_zero_invited_and_not_read_for_the_rest(api, db_session):
    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    got = await api.get(f"/api/v2/events/{event}/invites", headers=token)
    assert got.status_code == 200, got.text
    s = stages(got.json())
    assert [s[k]["count"] for k in ("invited", "responded")] == [0, 0]
    assert s["registered"]["count"] is None and "Not read here yet" in s["registered"]["note"]
    assert s["attended"]["count"] is None and "Not read here yet" in s["attended"]["note"]
    assert got.json()["personal_invites"] == []


async def test_started_sequences_replies_guests_and_personal_invite_tasks_are_counted(api, db_session):
    token, owner, deal, dana, pia, event, sequence = await stage(api, db_session, switch=True)
    base = f"/api/v2/events/{event}/sequences"
    assert (await api.post(base, json={"sequence_id": sequence, "group": "active_deal"}, headers=token)).status_code == 201
    assert (await api.post(base, json={"sequence_id": sequence, "group": "already_prospected"}, headers=token)).status_code == 201
    before = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert stages(before)["invited"]["count"] == 1 and stages(before)["responded"]["count"] == 0
    assert [(t["account_name"], t["owner"]["name"], t["status"]) for t in before["personal_invites"]] == [("Deal Co", "Dee", "open")]
    await db_session.execute(update(EnrollmentRecord).where(EnrollmentRecord.contact_id == pia).values(replied_at=NOW))
    await insert_row(db_session, "event_guests", event_id=event, person="Pia", attended=True, gift_given=False, created_at=NOW, workspace="sales")
    await insert_row(db_session, "event_guests", event_id=event, person="Other", attended=None, gift_given=False, created_at=NOW, workspace="sales")
    await db_session.commit()
    after = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert [stages(after)[k]["count"] for k in ("invited", "responded", "registered", "attended")] == [1, 1, None, 1]


async def test_reading_the_funnel_changes_nothing(api, db_session):
    token, *_rest, event, sequence = await stage(api, db_session, switch=True)
    before = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    again = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert before == again and before["personal_invites"] == []


@pytest.mark.parametrize("role", ["ae", "sdr", "partnerships", "viewer"])
async def test_other_roles_are_refused(api, db_session, role):
    _, token = await who(db_session, role, "Rae")
    event = await make_event(db_session)
    assert (await api.get(f"/api/v2/events/{event}/invites", headers=token)).status_code == 403


async def test_an_unknown_event_is_a_404_and_no_token_is_a_401(api, db_session):
    import uuid

    _, token = await who(db_session, "marketing", "Mia")
    assert (await api.get(f"/api/v2/events/{uuid.uuid4()}/invites", headers=token)).status_code == 404
    assert (await api.get(f"/api/v2/events/{uuid.uuid4()}/invites")).status_code in (401, 403)


async def _signup(db_session, event, email, name, company=None):
    await insert_row(db_session, "event_signups", event_id=event, form_key="fireside", name=name, email=email, company=company, created_at=NOW)


async def test_registered_counts_sign_ups_and_matches_work_domains_never_personal_ones(api, db_session):
    from tests.gtm.factories import make_account

    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    await make_account(db_session, name="Acme Inc", domain="acmetest.io", abm_tier="tier_1")
    await make_account(db_session, name="Plain Co", domain="plaintest.io")
    await _signup(db_session, event, "ann@acmetest.io", "Ann", "Acme")
    await _signup(db_session, event, "Bo@PlainTest.io", "Bo")
    await _signup(db_session, event, "gus@gmail.com", "Gus")
    await _signup(db_session, event, "nia@unknowntest.io", "Nia", "New")
    await db_session.commit()
    body = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert stages(body)["registered"]["count"] == 4 and "2 matched" in stages(body)["registered"]["note"]
    by_domain = {r["domain"]: r for r in body["registered"]}
    assert all(set(r) == {"domain", "signed_up", "match", "account_id", "account_name", "tier_1"} for r in body["registered"])  # no name, no email, no company
    assert "ann@" not in str(body).lower() and "gus@" not in str(body).lower()
    assert (by_domain["acmetest.io"]["match"], by_domain["acmetest.io"]["account_name"], by_domain["acmetest.io"]["tier_1"]) == ("account", "Acme Inc", True)
    assert (by_domain["plaintest.io"]["match"], by_domain["plaintest.io"]["tier_1"]) == ("account", False)
    assert (by_domain["unknowntest.io"]["match"], by_domain["unknowntest.io"]["account_id"]) == ("not_matched", None)
    personal = [r for r in body["registered"] if r["match"] == "personal_email"]
    assert len(personal) == 1 and personal[0]["domain"] is None and personal[0]["account_id"] is None and personal[0]["signed_up"]
    assert "1 not matched" in stages(body)["registered"]["note"] and "1 personal address" in stages(body)["registered"]["note"]


async def test_a_personal_address_is_not_matched_even_when_an_account_has_that_domain(api, db_session):
    from tests.gtm.factories import make_account

    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    await make_account(db_session, name="Mail Co", domain="gmail.com")
    await _signup(db_session, event, "someone@gmail.com", "Sam")
    await db_session.commit()
    row = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()["registered"][0]
    assert row["match"] == "personal_email" and row["account_id"] is None


async def test_an_account_in_another_workspace_with_the_same_domain_is_not_shown_or_counted_as_matched(api, db_session):
    from tests.gtm.factories import make_account

    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    other = await make_account(db_session, name="Partner Only Co", domain="partneronly.io")
    await insert_row(db_session, "company_workspace", company_id=other, workspace="partner", status="open")
    await make_account(db_session, name="Ours Co", domain="ours.io")
    await _signup(db_session, event, "pat@partneronly.io", "Pat")
    await _signup(db_session, event, "olly@ours.io", "Olly")
    await db_session.commit()
    body = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    rows = {r["domain"]: r for r in body["registered"]}
    assert (rows["partneronly.io"]["match"], rows["partneronly.io"]["account_name"], rows["partneronly.io"]["account_id"]) == ("not_matched", None, None)
    assert rows["ours.io"]["match"] == "account" and "1 matched" in stages(body)["registered"]["note"]
    assert "Partner Only Co" not in str(body)


async def test_registered_reads_zero_not_unknown_once_the_event_has_a_sign_up_form(api, db_session):
    _, token = await who(db_session, "marketing", "Mia")
    event = await make_event(db_session)
    await insert_row(db_session, "website_forms", form_key="fs-test", event_id=event, label="Fireside form", lead_type="event", created_at=NOW)
    await db_session.commit()
    body = (await api.get(f"/api/v2/events/{event}/invites", headers=token)).json()
    assert stages(body)["registered"]["count"] == 0 and body["registered"] == []


async def test_registered_belongs_to_its_own_event_and_reading_it_changes_nothing(api, db_session):
    _, token = await who(db_session, "marketing", "Mia")
    mine, other = await make_event(db_session), await make_event(db_session, name="Other Summit")
    await _signup(db_session, other, "x@elsewheretest.io", "Elsa")
    await db_session.commit()
    first = (await api.get(f"/api/v2/events/{mine}/invites", headers=token)).json()
    assert first["registered"] == [] and stages(first)["registered"]["count"] is None
    assert first == (await api.get(f"/api/v2/events/{mine}/invites", headers=token)).json()
