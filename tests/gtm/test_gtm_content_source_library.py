"""Brief agent payload: the source library carries the approved facts sent and the client permissions in force (granted, not expired) for the customers they are about; an anonymised customer is
never named in any of it; the tier is the account's, else that of the one customer the facts are about. Studio is never called."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import pipeline
from tests.gtm.factories import make_account, make_deal
from tests.gtm.test_gtm_content_links import FACTS, PERMS, _marketer

NAME = "Keka HR Technologies"
STANDS = "a UK payroll and HR software provider"


async def _grant(api, mine, account, kind, *, status="granted", scope=None, expires=None):
    made = await api.post(PERMS, headers=mine, json={"account_id": str(account), "kind": kind})
    assert made.status_code == 201, made.text
    sent = {"status": status, "granted_by_name": "Jo Park", "evidence_url": "https://drive.example/s.pdf", **({"scope": scope} if scope else {}), **({"expires_on": expires} if expires else {})}
    if status != "requested":
        assert (await api.patch(f"{PERMS}/{made.json()['id']}", headers=mine, json=sent)).status_code == 200
    return made.json()["id"]


async def _approved(api, mine, theirs, account, claim, **more):
    made = await api.post(FACTS, headers=mine, json={"account_id": str(account), "claim": claim, "value": "4 weeks", "source_url": "https://mail.example/t/9", **more})
    assert made.status_code == 201, made.text
    assert (await api.post(f"{FACTS}/{made.json()['id']}/approve", headers=theirs)).status_code == 200
    return made.json()["id"]


async def _piece(api, mine, account, fact_ids):
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Pillar", "account_id": str(account), "fact_ids": fact_ids})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_the_source_library_has_the_facts_and_only_the_permissions_in_force(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    await make_deal(db_session, account, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "Encore went live in 4 weeks")
    ok = await _grant(api, mine, account, "quote", scope="Quote them on onboarding", expires="2099-01-01")
    await _grant(api, mine, account, "logo", status="requested")
    old = await _grant(api, mine, account, "reference", expires="2099-01-01")
    await db_session.execute(text("UPDATE client_permissions SET expires_on = '2020-01-01' WHERE id = :id"), {"id": old})
    await db_session.commit()
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Pillar 1", notes=None)
    kinds = [(e["type"], e["source_id"]) for e in got["source_library"]]
    assert kinds == [("approved_fact", f"fact:{fact}"), ("client_permission", f"permission:{ok}")]
    assert got["source_library"][0]["summary"] == "Encore went live in 4 weeks (4 weeks)" and "Quote them on onboarding" in got["source_library"][1]["summary"]
    # one entry per client, only what is in force: the quote is allowed; the requested logo and the expired reference are not. The approved fact being sent is the number's sign-off: numbers_ok is true
    assert got["client_permissions"] == [{"client": "Encore Co", "name_ok": False, "quote_ok": True, "numbers_ok": True, "logo_ok": False, "notes": "Quote them on onboarding"}]


async def test_a_client_with_an_approved_fact_and_no_permission_record_has_numbers_ok(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    await make_deal(db_session, account, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "Encore went live in 4 weeks")
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Pillar 1", notes=None)
    assert got["client_permissions"] == [{"client": "Encore Co", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}]
    assert got["claims_audit_inputs"]["permissions"] == [{"client": "Encore Co", "display_name": "Encore Co", "named": True}] and got["claims_audit_inputs"]["facts"][0]["display_name"] == "Encore Co"


async def test_an_anonymised_customer_is_never_named_in_the_source_library_or_the_permissions(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "A mid-size HRTech cut setup to 4 weeks", named=False, anonymised_name=STANDS)
    await _grant(api, mine, account, "case_study", scope="Keka may be quoted", expires="2099-01-01")
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Keka story", notes=None)
    assert "keka" not in json.dumps(got).lower()  # nowhere in the payload, the claims_audit_inputs key included
    audit = got["claims_audit_inputs"]
    assert set(audit) == {"facts", "permissions"} and audit["facts"][0]["display_name"] == STANDS and audit["facts"][0]["fact_id"] == got["approved_facts"][0]["fact_id"]
    assert [(p["client"], p["display_name"], p["named"]) for p in audit["permissions"]] == [(STANDS, STANDS, False)]
    assert [e["type"] for e in got["source_library"]] == ["approved_fact", "client_permission"]
    assert STANDS in got["source_library"][1]["summary"] and got["client_permissions"][0]["client"] == STANDS and got["accounts"][0]["name"] == STANDS
    assert got["client_permissions"][0]["name_ok"] is False and got["client_permissions"][0]["numbers_ok"] is True  # an anonymised client's name is never allowed; its approved number is signed off


async def test_an_anonymised_client_with_a_fact_and_no_permission_is_listed_under_its_stand_in(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "A mid-size HRTech cut setup to 4 weeks", named=False, anonymised_name=STANDS)
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Keka story", notes=None)
    assert got["client_permissions"] == [{"client": STANDS, "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}]
    assert "keka" not in json.dumps(got).lower()


async def test_the_tier_is_the_accounts_else_the_one_customer_the_facts_name_else_unknown(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co", abm_tier="tier_1")
    await make_deal(db_session, account, stage="closed_won")
    other = await make_account(db_session, name="Abrigo")
    await make_deal(db_session, other, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "Encore went live in 4 weeks")
    await _approved(api, mine, theirs, other, "Abrigo halved status calls")
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    assert (await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme=None, notes=None))["tier"] == "tier_1"
    named = await pipeline.payload(db_session, None, asset_type="page", channel=None, program=None, theme="Encore Co story", notes=None)
    assert named["tier"] == "tier_1" and named["request"]["tier"] == "tier_1"  # a sequence run with no account, whose theme names the customer
    assert (await pipeline.payload(db_session, None, asset_type="page", channel=None, program=None, theme="no customer named", notes=None))["tier"] == "unknown"  # all facts sent: several customers
