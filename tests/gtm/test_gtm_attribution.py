"""Lead attribution: campaign, asset and UTM fields are tidied, kept, and never cost a lead; first touch wins downstream."""
from __future__ import annotations

from app.services.marketing_share import carry_attribution
from gtm.modules.intake.attribution import ATTRIBUTION_KEYS, normalise
from tests.gtm.factories import bearer, make_user, token_for


def test_normalise_trims_lowercases_truncates_and_drops_empties():
    got = normalise({"campaign": "  Q4   Launch ", "asset": "", "utm_source": " LinkedIn ", "utm_medium": "CPC", "utm_campaign": "Q4_Launch",
                     "utm_content": "Hero  A", "utm_term": None, "landing_page_url": "x" * 3000, "ignored": "y"})  # fmt: skip
    assert got["campaign"] == "Q4 Launch" and "asset" not in got and "utm_term" not in got and "ignored" not in got
    assert (got["utm_source"], got["utm_medium"], got["utm_campaign"], got["utm_content"]) == ("linkedin", "cpc", "q4_launch", "Hero A")
    assert len(got["landing_page_url"]) == 2000
    assert len(normalise({"campaign": "c" * 500})["campaign"]) == 200


def test_normalise_fills_missing_utm_from_the_landing_page_but_explicit_fields_win():
    url = "https://beacon.li/demo?utm_source=Google&utm_medium=cpc&utm_campaign=Spring&utm_content=a&utm_term=ai+crm&x=1"
    got = normalise({"landing_page_url": url, "utm_source": "newsletter"})
    assert got["utm_source"] == "newsletter" and got["utm_medium"] == "cpc" and got["utm_campaign"] == "spring"
    assert got["utm_content"] == "a" and got["utm_term"] == "ai crm" and set(got) <= set(ATTRIBUTION_KEYS)


def test_click_ids_are_kept_as_sent_and_read_from_the_landing_page_when_missing():
    got = normalise({"gclid": " Cj0KCQ-AbC_123 ", "li_fat_id": "", "landing_page_url": "https://beacon.li/demo?utm_source=Google&gclid=ignored&rdt_cid=RdT9&fbclid=IwAR0x&gbraid=0AAA"})
    assert got["gclid"] == "Cj0KCQ-AbC_123"  # the field wins, trimmed, case kept
    assert got["rdt_cid"] == "RdT9" and got["fbclid"] == "IwAR0x" and got["gbraid"] == "0AAA" and "li_fat_id" not in got and "wbraid" not in got
    assert len(normalise({"gclid": "g" * 500})["gclid"]) == 200


def test_normalise_never_raises_on_junk():
    assert normalise(None) == {} and normalise("nope") == {} and normalise({}) == {}
    assert normalise({"campaign": {"a": 1}, "asset": [1], "utm_source": 7, "landing_page_url": "http://[bad"}) == {"utm_source": "7", "landing_page_url": "http://[bad"}


class _Row:
    marketing_attribution = None


def test_first_touch_wins_and_is_never_overwritten():
    row = _Row()
    assert carry_attribution(row, {"utm_source": "google", "junk": "x"}) is True and row.marketing_attribution == {"utm_source": "google"}
    assert carry_attribution(row, {"utm_source": "linkedin"}) is False and row.marketing_attribution == {"utm_source": "google"}
    assert carry_attribution(_Row(), {"utm_source": ""}) is False and carry_attribution(_Row(), "junk") is False


async def test_a_lead_keeps_its_attribution_and_junk_never_rejects_it(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = (await api.post("/api/v2/intake/keys", json={"name": "Website", "channel": "other:Website"}, headers=bearer(admin))).json()["key"]
    send = {"X-Beacon-Key": key}
    one = await api.post("/api/v2/intake/leads", json={"email": "a@northwind.example", "campaign": "Q4 Launch", "utm_source": "LinkedIn",
                                                        "landing_page_url": "https://beacon.li/x?utm_medium=Social&utm_term=crm"}, headers=send)  # fmt: skip
    junk = await api.post("/api/v2/intake/leads", json={"email": "b@northwind.example", "campaign": "c" * 900, "asset": {"a": 1}, "utm_source": 5}, headers=send)
    assert one.status_code == 202 and junk.status_code == 202 and junk.json()["pending"] == 1 and junk.json()["errors"] == []

    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"]}
    assert items["a@northwind.example"]["attribution"] == {
        "campaign": "Q4 Launch", "asset": None, "utm_source": "linkedin", "utm_medium": "social", "utm_campaign": None, "utm_content": None,
        "utm_term": "crm", "gclid": None, "gbraid": None, "wbraid": None, "li_fat_id": None, "rdt_cid": None, "fbclid": None, "fbc": None,
        "landing_page_url": "https://beacon.li/x?utm_medium=Social&utm_term=crm", "referrer_url": None, "touch_channel": "LinkedIn", "touch_group": "Organic social",
    }
    assert len(items["b@northwind.example"]["attribution"]["campaign"]) == 200 and items["b@northwind.example"]["attribution"]["utm_source"] == "5"


async def test_an_import_fills_rows_from_the_list_defaults_and_a_hand_added_lead_keeps_its_fields(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    imported = await api.post("/api/v2/intake/import", json={"form": "Summit", "attribution": {"campaign": "Summit 26", "utm_source": "Event"},
                                                             "rows": [{"email": "c@northwind.example"}, {"email": "d@northwind.example", "campaign": "Own"}]}, headers=bearer(admin))  # fmt: skip
    assert imported.status_code == 200, imported.text
    added = await api.post("/api/v2/intake/leads/add", json={"email": "e@northwind.example", "name": "Eve Hand", "utm_medium": "Email"}, headers=bearer(admin))
    assert added.status_code in (200, 201, 202), added.text
    items = {i["email"]: i["attribution"] for i in (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"]}
    assert items["c@northwind.example"]["campaign"] == "Summit 26" and items["c@northwind.example"]["utm_source"] == "event"
    assert items["d@northwind.example"]["campaign"] == "Own" and items["d@northwind.example"]["utm_source"] == "event"
    assert items["e@northwind.example"]["utm_medium"] == "email"


async def test_a_lead_with_a_click_id_keeps_it(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = (await api.post("/api/v2/intake/keys", json={"name": "Website", "channel": "other:Website"}, headers=bearer(admin))).json()["key"]
    sent = await api.post("/api/v2/intake/leads", json={"email": "c@northwind.example", "utm_source": "Google", "gclid": "Cj0KCQ-AbC", "li_fat_id": "9f3a",
                                                         "landing_page_url": "https://beacon.li/demo?rdt_cid=RdT9"}, headers={"X-Beacon-Key": key})  # fmt: skip
    assert sent.status_code == 202
    items = {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"]}
    got = items["c@northwind.example"]["attribution"]
    assert (got["gclid"], got["li_fat_id"], got["rdt_cid"], got["utm_source"]) == ("Cj0KCQ-AbC", "9f3a", "RdT9", "google")
