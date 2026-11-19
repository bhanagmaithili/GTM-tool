"""Fireside events (D43-1, D43-3): the champion list from granted permissions and Tier 1 accounts, and Framer sign-ups kept against the event. Nothing is sent."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.modules.advocacy import permissions
from tests.gtm.factories import bearer, insert_row, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_website_form import _send, _setup
from tests.gtm.test_gtm_content_sequences import _marketer

EVENTS = "/api/v2/events"


async def _event(db_session, name="Customer fireside"):
    return await insert_row(db_session, "events", name=name, type="roundtable", format="Fireside chat", status="Proposed", workspace="marketing")


async def _permission(db_session, account, kind, status, expires=None):
    await db_session.execute(text("INSERT INTO client_permissions (id, account_id, kind, status, expires_on, created_at, updated_at) VALUES (gen_random_uuid(), :a, :k, :s, :e, now(), now())"), {"a": account, "k": kind, "s": status, "e": expires})


async def test_the_champion_list_is_granted_permissions_and_tier_1_with_the_people_marked_champion(api, db_session):
    today = permissions.today()
    granted = await make_account(db_session, name="Granted Co", domain="granted.example")
    lapsed = await make_account(db_session, name="Lapsed Co", domain="lapsed.example")
    asked = await make_account(db_session, name="Asked Co", domain="asked.example")
    tier1 = await make_account(db_session, name="Tier One Co", domain="tier1.example", abm_tier="tier_1")
    plain = await make_account(db_session, name="Plain Co", domain="plain.example")
    await _permission(db_session, granted, "reference", "granted", today + timedelta(days=60))
    await _permission(db_session, lapsed, "reference", "granted", today - timedelta(days=1))
    await _permission(db_session, asked, "reference", "requested")
    champion = await make_prospect(db_session, granted, email="chris@granted.example", buying_role="champion")
    await make_prospect(db_session, granted, email="other@granted.example", buying_role="economic_buyer")
    await make_prospect(db_session, plain, email="p@plain.example", buying_role="champion")
    event = await _event(db_session)
    await db_session.commit()
    _, mkt = await _marketer(db_session)

    body = (await api.get(f"{EVENTS}/{event}/fireside/champions", headers=mkt)).json()
    rows = {r["account"]: r for r in body["accounts"]}
    assert set(rows) == {"Granted Co", "Tier One Co"}  # lapsed, only-asked and unlisted accounts stay off
    assert rows["Granted Co"]["why"] == ["Reference permission granted"] and [c["contact_id"] for c in rows["Granted Co"]["champions"]] == [str(champion)]
    assert rows["Granted Co"]["permission_expires_on"] == str(today + timedelta(days=60))
    assert rows["Tier One Co"]["why"] == ["Tier 1"] and rows["Tier One Co"]["champions"] == []
    assert body["accounts"][0]["account"] == "Granted Co"  # the account with a champion first
    assert tier1 and (await api.get(f"{EVENTS}/{event}/fireside/champions", headers={**bearer(token_for(await make_user(db_session, role="ae"), "ae"))})).status_code == 403


async def test_a_form_chosen_for_the_event_registers_each_person_once_and_still_makes_the_lead(api, db_session):
    admin = await _setup(api, db_session)
    event, other = await _event(db_session), await _event(db_session, "Other fireside")
    await db_session.commit()
    url = f"{EVENTS}/{event}/fireside"
    assert (await api.put(f"{url}/signup-form", json={"form_key": "nope"}, headers=bearer(admin))).status_code == 404
    _, mkt = await _marketer(db_session)
    ae = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.put(f"{url}/signup-form", json={"form_key": "demo"}, headers=ae)).status_code == 403  # only the people who edit events
    assert (await api.put(f"{url}/signup-form", json={"form_key": "ebook"}, headers=bearer(admin))).json()["form_key"] == "ebook"
    assert (await api.put(f"{EVENTS}/{other}/fireside/signup-form", json={"form_key": "ebook"}, headers=bearer(admin))).status_code == 422  # one form, one event

    first = await _send(api, "ebook", {"email": "Ada@acme.example", "First name": "Ada", "Last name": "L", "Company name": "Acme"}, submission="s-1")
    assert first.status_code in (200, 202)
    await _send(api, "ebook", {"email": "ada@acme.example", "First name": "Ada"}, submission="s-2")  # the same person again
    await _send(api, "demo", {"email": "bo@acme.example"}, submission="s-3")  # another form: no sign-up
    seen = (await api.get(f"{url}/signups", headers=mkt)).json()
    assert seen["form_key"] == "ebook" and [(s["name"], s["email"], s["company"]) for s in seen["signups"]] == [("Ada L", "ada@acme.example", "Acme")]
    assert seen["signups"][0]["lead_id"] is not None
    assert (await db_session.scalar(text("SELECT count(*) FROM inbound_leads"))) >= 2  # the leads are still made

    assert (await api.put(f"{url}/signup-form", json={"form_key": None}, headers=bearer(admin))).json()["form_key"] is None
    await _send(api, "ebook", {"email": "cy@acme.example"}, submission="s-4")
    assert len((await api.get(f"{url}/signups", headers=mkt)).json()["signups"]) == 1


async def test_the_fireside_tab_shows_only_on_a_fireside_chat_and_only_to_marketing_and_events_people(api, db_session):
    fireside = await _event(db_session)
    plain = await insert_row(db_session, "events", name="Plain roundtable", type="roundtable", format="Dinner", status="Proposed", workspace="marketing")
    booth = await insert_row(db_session, "events", name="Booth show", type="tradeshow", format="Fireside chat", status="Proposed", workspace="marketing")
    await db_session.commit()
    _, mkt = await _marketer(db_session)
    ae = bearer(token_for(await make_user(db_session, role="ae"), "ae"))

    def keys(response):
        return [t["key"] for t in response.json()["tabs"]]

    assert "fireside" in keys(await api.get(f"{EVENTS}/{fireside}/detail", headers=mkt))
    assert "fireside" not in keys(await api.get(f"{EVENTS}/{plain}/detail", headers=mkt))  # another format of roundtable
    assert "fireside" not in keys(await api.get(f"{EVENTS}/{booth}/detail", headers=mkt))  # the label never changes the type
    seen = await api.get(f"{EVENTS}/{fireside}/detail", headers=ae)
    assert seen.status_code != 200 or "fireside" not in keys(seen)  # a Sales role never gets the tab
