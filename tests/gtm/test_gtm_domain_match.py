"""Which account a lead's domain belongs to: own domain, another domain of an account, the parent of a subdomain; never through a shared host; one set-based query."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import event

from gtm.modules.intake import domain_match
from tests.gtm.factories import make_account

pytestmark = pytest.mark.asyncio


def test_a_shared_host_is_never_a_parent():
    assert domain_match.parents("acme.github.io") == [] and domain_match.parents("x.acme.vercel.app") == ["acme.vercel.app"] and domain_match.parents("bucket.s3.amazonaws.com") == ["s3.amazonaws.com"]
    assert domain_match.parents("mail.acme.com") == ["acme.com"] and domain_match.parents("mail.eu.acme.com") == ["eu.acme.com", "acme.com"] and domain_match.parents("acme.co.uk") == []
    assert domain_match.parents("shop.brand.myshopify.com") == ["brand.myshopify.com"]


async def test_two_companies_under_a_shared_host_do_not_match_each_other_but_the_real_ones_still_do(db_session):
    host = await make_account(db_session, name="Pages Host", domain="github.io")
    real = await make_account(db_session, name="Real Co", domain="realco.example", additional_domains=json.dumps(["realco-old.example"]))
    await db_session.commit()
    found = await domain_match.find(db_session, {"acme.github.io", "other.github.io", "github.io", "mail.realco.example", "realco-old.example", "x.eu.realco-old.example", "mail.vercel.app", "x.eu.unknown.example"})
    assert {d: a.id for d, a in found.items()} == {"github.io": host, "mail.realco.example": real, "realco-old.example": real, "x.eu.realco-old.example": real}  # acme.github.io and other.github.io match nothing; an account that IS github.io still matches itself
    assert "x.eu.unknown.example" not in found and "mail.vercel.app" not in found  # a parent matches only when it is an account's own or other domain


async def test_a_page_of_domains_costs_one_query_however_long_it_is(db_session):
    for i in range(20):
        await make_account(db_session, name=f"Co {i}", domain=f"co{i}.example", additional_domains=json.dumps([f"old{i}.example"]))
    await db_session.commit()
    seen: list[str] = []
    engine = db_session.sync_session.get_bind()

    def listener(conn, cursor, statement, *a):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", listener)
    try:
        found = await domain_match.find(db_session, {f"mail.co{i}.example" for i in range(20)} | {f"old{i}.example" for i in range(20)} | {"new.example"})
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    selects = [q for q in seen if q.lstrip().upper().startswith("SELECT")]
    assert len(found) == 40 and len(selects) == 1
    assert sum("jsonb_exists_any" in q.lower() or "?|" in q for q in selects) == 1  # one "has any of these" test, not one per candidate
