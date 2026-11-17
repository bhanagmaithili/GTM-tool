"""The CRM's side of the event fit check (no HTTP: our CRM data never leaves the CRM): domains reduced to registrable ones aware of shared public suffixes, one grouped read per table, facts per domain, Tier 1 list loaded or not."""

from __future__ import annotations

from sqlalchemy import event, text

from gtm.modules.events import fit_join
from tests.gtm.factories import make_account, make_deal, make_user


def test_domains_are_reduced_to_registrable_domains_deduplicated_and_our_own_left_out():
    wanted, ours = fit_join.normalise(
        ["https://www.Shopify.com/events", "shopify.com", "app.avalara.com", "beacon.li", "not a domain", ""]
    )
    assert wanted == ["shopify.com", "avalara.com"] and ours == ["beacon.li"]


def test_shared_public_suffixes_never_merge_different_companies():
    assert fit_join.normalise(["a.co.uk", "b.co.uk", "www.shop.acme.co.uk", "acme.co.uk", "x.com.au", "y.com.au", "shop.z.co.nz", "w.com.br", "q.or.jp", "m.org.uk"])[0] == [
        "a.co.uk", "b.co.uk", "acme.co.uk", "x.com.au", "y.com.au", "z.co.nz", "w.com.br", "q.or.jp", "m.org.uk",
    ]  # fmt: skip
    assert fit_join.registrable("https://user@www.Mail.Acme.co.uk:8080/path?x=1") == "acme.co.uk"
    assert (
        fit_join.registrable("id.me") == "id.me" and fit_join.registrable("shop.id.me") == "id.me"
    )  # id is only a suffix under .id
    assert (
        fit_join.registrable("co.uk") == ""
        and fit_join.registrable("localhost") == ""
        and fit_join.registrable("") == ""
    )


async def test_a_known_domain_reads_its_account_facts_and_an_unknown_one_is_just_not_in_the_crm(db_session):
    owner = await make_user(db_session, role="ae")
    known = await make_account(
        db_session, name="Shopify", domain="shopify.com", assigned_to_id=owner, icp_tier="A", icp_verdict="target"
    )
    deal_owner = await make_user(db_session, role="ae")
    await make_deal(db_session, known, name="Shopify - Beacon", stage="demo_done", assigned_to_id=deal_owner)
    await db_session.execute(text("UPDATE companies SET abm_tier = 'Tier 1' WHERE id = :id"), {"id": known})
    parked = await make_account(db_session, name="Totango", domain="totango.com")
    await db_session.execute(text("UPDATE companies SET account_status = 'not_a_fit' WHERE id = :id"), {"id": parked})
    await db_session.flush()
    by = await fit_join.facts_for(db_session, ["https://www.shopify.com", "totango.com", "ghost-co.example"])
    shop = by["shopify.com"]
    assert (shop.in_crm, shop.name, shop.icp_tier, shop.icp_verdict, shop.open_deal, shop.owner.id) == (
        True,
        "Shopify",
        "A",
        "target",
        True,
        owner,
    )
    assert shop.abm_tier == "Tier 1" and shop.tier1 is True and shop.status == "active_deal" and shop.deal_owner
    assert shop.deal_stage == "demo_done" and shop.customer is False and shop.competitor is None
    assert (
        by["totango.com"].not_a_fit is True
        and by["totango.com"].do_not_contact is False
        and by["totango.com"].tier1 is False
    )
    ghost = by["ghost-co.example"]
    assert ghost.in_crm is False and ghost.account_id is None and ghost.name is None and ghost.status is None


async def test_the_join_reads_in_a_fixed_number_of_queries_not_one_per_domain(db_session):
    for i in range(30):
        await make_account(db_session, name=f"Co {i}", domain=f"co{i}.com")
    await db_session.flush()
    seen: list[str] = []
    bind = db_session.get_bind()
    engine = bind.sync_engine if hasattr(bind, "sync_engine") else bind
    listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        await fit_join.facts_for(db_session, [f"co{i}.com" for i in range(3)])
        n_few = len(seen)
        seen.clear()
        await fit_join.facts_for(db_session, [f"co{i}.com" for i in range(30)])
        n_many = len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert n_many == n_few  # 10x the domains, the same number of reads


async def test_our_own_domains_are_left_out_and_nothing_is_written(db_session):
    await make_account(db_session, name="Beacon", domain="beacon.li")
    await db_session.flush()
    before = (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar()
    out = await fit_join.facts_for(db_session, ["beacon.li", "x-corp.example"])
    assert list(out) == ["x-corp.example"]
    assert (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar() == before


async def test_the_tier_1_list_counts_as_loaded_only_when_some_account_has_an_abm_tier(db_session):
    a = await make_account(db_session, name="A", domain="a.example")
    await db_session.flush()
    assert await fit_join.tier1_list_loaded(db_session) is False  # none has one: Tier 1 cannot be counted yet
    await db_session.execute(text("UPDATE companies SET abm_tier = 'Tier 2' WHERE id = :id"), {"id": a})
    assert await fit_join.tier1_list_loaded(db_session) is True
    assert (
        fit_join.is_tier1("Tier 1")
        and fit_join.is_tier1("t-1")
        and fit_join.is_tier1("1")
        and not fit_join.is_tier1("Tier 2")
        and not fit_join.is_tier1(None)
    )


async def test_a_database_without_recotap_reads_null_not_an_error(db_session):
    await make_account(db_session, name="R", domain="r.example")
    await db_session.flush()
    await db_session.execute(text("DROP TABLE IF EXISTS recotap_accounts CASCADE"))  # no table: the score reads as null
    got = (await fit_join.facts_for(db_session, ["r.example"]))["r.example"]
    assert got.in_crm is True and got.recotap_score is None and got.recotap_tier is None
