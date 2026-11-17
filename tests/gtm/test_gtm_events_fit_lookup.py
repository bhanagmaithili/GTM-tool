"""F1: the CRM lookup for Studio's event fit research: service token only, up to 500 domains, one grouped read, facts per domain, a missing list for fields with no source."""

from __future__ import annotations

import pytest
from sqlalchemy import event, text

from gtm.modules.events import fit_lookup, fit_lookup_api
from tests.gtm.factories import make_account, make_deal, make_user

URL = "/api/v2/events/fit/lookup"
BEARER = {"Authorization": "Bearer service-1"}


@pytest.fixture(autouse=True)
def service_token(monkeypatch):
    async def token_ok(session, presented):
        return presented == "service-1"

    monkeypatch.setattr(fit_lookup_api.connection, "token_ok", token_ok)


def test_domains_are_reduced_to_registrable_domains_deduplicated_and_our_own_left_out():
    wanted, ours = fit_lookup.normalise(
        ["https://www.Shopify.com/events", "shopify.com", "app.avalara.com", "beacon.li", "not a domain", ""]
    )
    assert wanted == ["shopify.com", "avalara.com"] and ours == ["beacon.li"]


def test_shared_public_suffixes_never_merge_different_companies():
    assert fit_lookup.normalise(["a.co.uk", "b.co.uk", "www.shop.acme.co.uk", "acme.co.uk", "x.com.au", "y.com.au", "shop.z.co.nz", "w.com.br", "q.or.jp", "m.org.uk"])[0] == [
        "a.co.uk", "b.co.uk", "acme.co.uk", "x.com.au", "y.com.au", "z.co.nz", "w.com.br", "q.or.jp", "m.org.uk",
    ]  # fmt: skip
    assert fit_lookup.registrable("https://user@www.Mail.Acme.co.uk:8080/path?x=1") == "acme.co.uk"
    assert (
        fit_lookup.registrable("id.me") == "id.me" and fit_lookup.registrable("shop.id.me") == "id.me"
    )  # id is only a suffix under .id
    assert (
        fit_lookup.registrable("co.uk") == ""
        and fit_lookup.registrable("localhost") == ""
        and fit_lookup.registrable("") == ""
    )


async def test_only_the_studio_service_token_gets_in(api, db_session):
    await db_session.commit()
    assert (await api.post(URL, json={"domains": ["shopify.com"]})).status_code == 401
    assert (
        await api.post(URL, json={"domains": ["shopify.com"]}, headers={"Authorization": "Bearer nope"})
    ).status_code == 401
    assert (await api.post(URL, json={"domains": ["shopify.com"]}, headers=BEARER)).status_code == 200


async def test_more_than_500_domains_or_none_is_refused(api, db_session):
    await db_session.commit()
    assert (await api.post(URL, json={"domains": [f"d{i}.com" for i in range(501)]}, headers=BEARER)).status_code == 422
    assert (await api.post(URL, json={"domains": []}, headers=BEARER)).status_code == 422
    assert (await api.post(URL, json={"domains": [f"d{i}.com" for i in range(500)]}, headers=BEARER)).status_code == 200


async def test_a_known_domain_reads_its_account_facts_and_an_unknown_one_is_just_not_in_the_crm(api, db_session):
    owner = await make_user(db_session, role="ae")
    known = await make_account(
        db_session, name="Shopify", domain="shopify.com", assigned_to_id=owner, icp_tier="A", icp_verdict="target"
    )
    deal_owner = await make_user(db_session, role="ae")
    await make_deal(db_session, known, name="Shopify - Beacon", stage="demo_done", assigned_to_id=deal_owner)
    await db_session.execute(text("UPDATE companies SET abm_tier = 'Tier 1' WHERE id = :id"), {"id": known})
    parked = await make_account(db_session, name="Totango", domain="totango.com")
    await db_session.execute(text("UPDATE companies SET account_status = 'not_a_fit' WHERE id = :id"), {"id": parked})
    await db_session.commit()
    out = (
        await api.post(
            URL, json={"domains": ["https://www.shopify.com", "totango.com", "ghost-co.example"]}, headers=BEARER
        )
    ).json()
    by = {f["domain"]: f for f in out["facts"]}
    shop = by["shopify.com"]
    assert (
        shop["in_crm"],
        shop["name"],
        shop["icp_tier"],
        shop["icp_verdict"],
        shop["open_deal"],
        shop["owner"]["id"],
    ) == (True, "Shopify", "A", "target", True, str(owner))
    assert shop["abm_tier"] == "Tier 1" and isinstance(shop["deal_owner"], str) and shop["deal_owner"]
    assert shop["deal_stage"] == "demo_done" and shop["customer"] is False and shop["competitor"] is None
    assert by["totango.com"]["not_a_fit"] is True and by["totango.com"]["do_not_contact"] is False
    ghost = by["ghost-co.example"]
    assert ghost["in_crm"] is False and ghost["account_id"] is None and ghost["name"] is None
    assert out["missing"] == ["competitor"]
    assert out["counts"] == {
        "domains": 3,
        "in_crm": 2,
        "customers": 0,
        "open_deals": 1,
        "recotap_hot_or_warm": 0,
        "set_aside": 1,
    }


async def test_the_lookup_reads_in_a_fixed_number_of_queries_not_one_per_domain(api, db_session):
    for i in range(30):
        await make_account(db_session, name=f"Co {i}", domain=f"co{i}.com")
    await db_session.commit()
    seen: list[str] = []
    engine = (
        db_session.get_bind().sync_engine if hasattr(db_session.get_bind(), "sync_engine") else db_session.get_bind()
    )
    listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        few = (await api.post(URL, json={"domains": [f"co{i}.com" for i in range(3)]}, headers=BEARER)).status_code
        n_few = len(seen)
        seen.clear()
        many = (await api.post(URL, json={"domains": [f"co{i}.com" for i in range(30)]}, headers=BEARER)).status_code
        n_many = len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert (few, many) == (200, 200) and n_many == n_few  # 10x the domains, the same number of reads


async def test_our_own_domains_are_left_out_and_writes_nothing(api, db_session):
    await make_account(db_session, name="Beacon", domain="beacon.li")
    await db_session.commit()
    before = (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar()
    out = (await api.post(URL, json={"domains": ["beacon.li", "x-corp.example"]}, headers=BEARER)).json()
    assert out["left_out"] == ["beacon.li"] and [f["domain"] for f in out["facts"]] == ["x-corp.example"]
    assert (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar() == before
