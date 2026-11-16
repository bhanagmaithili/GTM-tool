"""Approved facts (P-27): an anonymised fact can say what stands in for its customer ("a UK payroll and HR software provider"). That text replaces the name everywhere it is sent to an agent;
the real name never goes; with none set it stays "a customer". Studio is never called."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.client_facts import anonymise
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import pipeline
from tests.gtm.factories import make_account, make_deal
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer
from tests.gtm.test_gtm_client_facts_import import _file

NAME = "Keka HR Technologies"
STANDS = "a UK payroll and HR software provider"


async def _anonymised(api, mine, theirs, account, *, stands=STANDS, claim="A mid-size HRTech cut setup from 10 to 4 weeks", approve=True):
    body = {"account_id": str(account), "claim": claim, "value": "4 weeks", "source_url": f"{SOURCE}/k", "named": False, **({"anonymised_name": stands} if stands else {})}
    made = await api.post(URL, headers=mine, json=body)
    assert made.status_code == 201, made.text
    if approve:
        assert (await api.post(f"{URL}/{made.json()['id']}/approve", headers=theirs)).status_code == 200
    return made.json()


def test_the_scrub_uses_the_replacement_and_the_map_form_gives_each_name_its_own():
    assert anonymise.scrub("Keka grew", ["Keka"], STANDS) == f"{STANDS} grew" and anonymise.scrub("Keka grew", ["Keka"]) == "a customer grew"
    got = anonymise.scrub_deep({"a": ["Keka and Darwinbox"], "b": 3}, {"keka": STANDS, "darwinbox": "a payroll vendor"})
    assert got == {"a": [f"{STANDS} and a payroll vendor"], "b": 3} and anonymise.scrub_deep("Keka", ["Keka"]) == "a customer"


async def test_the_name_that_stands_in_replaces_the_customer_everywhere_a_studio_run_sees_it(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    old = await _anonymised(api, mine, theirs, account)
    await db_session.execute(text("UPDATE client_facts SET claim = 'Keka cut setup from 10 to 4 weeks' WHERE id = :id"), {"id": old["id"]})  # wording from before the flag
    await db_session.commit()
    secret = (await api.get(f"{URL}/for-studio?account_id={account}", headers=mine)).json()["facts"][0]
    assert (secret["customer"], secret["claim"], secret["source_url"]) == (STANDS, f"{STANDS} cut setup from 10 to 4 weeks", None) and "keka" not in json.dumps(secret).lower()
    bare = await _anonymised(api, mine, theirs, await make_account(db_session, name="Encore Co"), stands=None, claim="A mid-size firm cut it to 6 weeks")
    await db_session.execute(text("UPDATE client_facts SET claim = 'Encore cut it to 6 weeks' WHERE id = :id"), {"id": bare["id"]})
    await db_session.commit()
    assert bare["anonymised_name"] is None
    other = (await api.get(f"{URL}/for-studio?account_id={bare['account']['id']}", headers=mine)).json()["facts"][0]
    assert (other["customer"], other["claim"]) == ("a customer", "a customer cut it to 6 weeks")


async def test_a_stands_in_name_that_names_the_customer_is_refused_and_changing_it_asks_for_approval_again(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    refused = await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Cut it", "named": False, "anonymised_name": "the Keka payroll team"})
    assert refused.status_code == 422 and "still names the customer" in refused.text
    made = await _anonymised(api, mine, theirs, account, claim="Cut setup from 10 to 4 weeks")
    assert (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"anonymised_name": "Keka HR"})).status_code == 422
    changed = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"anonymised_name": "a payroll vendor"})).json()
    assert (changed["anonymised_name"], changed["status"]) == ("a payroll vendor", "draft")  # what it says changed, so approval is asked again


async def test_the_payload_and_the_theme_carry_the_stand_in_and_never_the_real_name(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")
    fact = await _anonymised(api, mine, theirs, account)
    await db_session.execute(text("UPDATE client_facts SET claim = 'Keka cut setup from 10 to 4 weeks' WHERE id = :id"), {"id": fact["id"]})
    await db_session.commit()
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Keka's story", "account_id": str(account), "fact_ids": [fact["id"]]})
    assert made.status_code == 201, made.text
    piece = await db_session.get(Piece, made.json()["id"])
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Why Keka HR switched", notes="Ask Keka for a quote")
    assert "keka" not in json.dumps(got).lower()
    assert got["accounts"][0]["name"] == STANDS and got["request"]["theme"] == f"Why {STANDS} switched" and got["notes"] == f"Ask {STANDS} for a quote"


async def test_the_csv_can_carry_an_anonymised_name_and_refuses_one_that_names_the_customer(api, db_session):
    _, mine = await _marketer(db_session)
    head = "ID,Customer,Final wording,Named/Anonymised,Source URL,Anonymised name\n"
    body = head + f"S-01,Keka,Cut setup to 4 weeks,Anonymised,{SOURCE}/1,{STANDS}\n" + f"S-02,Keka,Cut tickets 30%,Anonymised,{SOURCE}/2,the Keka team\n" + f"S-03,Abrigo,Went live fast,Named,{SOURCE}/3,{STANDS}\n"
    check = (await api.post(f"{URL}/import/dry-run", headers=mine, files=_file(body))).json()
    assert [r["action"] for r in check["rows"]] == ["create", "invalid", "create"] and "still names the customer" in check["rows"][1]["reason"]
    done = await api.post(f"{URL}/import/apply", headers=mine, files=_file(body), data={"confirm_sha": check["file_sha"]})
    assert done.status_code == 201, done.text
    facts = {f["external_id"]: f for f in (await api.get(URL, headers=mine)).json()}
    assert facts["S-01"]["anonymised_name"] == STANDS and facts["S-03"]["anonymised_name"] is None  # a named row keeps no stand-in
