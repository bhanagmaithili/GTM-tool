"""Approved facts (P-27): a Named / Anonymised flag. An anonymised fact never prints its customer's name in what a Studio run or the Brief agent receives."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.client_facts import anonymise
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import pipeline
from tests.gtm.factories import make_account, make_deal
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer

NAME = "Keka HR Technologies"


def test_the_guard_replaces_every_way_the_customer_is_written_and_nothing_else():
    names = anonymise.names_for(NAME, "Keka")
    assert "Keka HR Technologies" in names and "Keka" in names and "Keka HR" in names
    said = anonymise.scrub("Keka HR Technologies cut setup to 4 weeks; keka's team loved it. KEKA again, but Kekaboo is another word.", names)
    assert "keka" not in said.lower().replace("kekaboo", "") and "a customer" in said and "Kekaboo" in said
    assert anonymise.scrub("Cut setup to 4 weeks", names) == "Cut setup to 4 weeks" and anonymise.scrub(None, names) is None
    assert anonymise.mentions("saved by KEKA", names) and not anonymise.mentions("saved by a customer", names)
    assert anonymise.names_for(None, "  ") == []


async def _anonymised(api, mine, theirs, account, claim="A mid-size HRTech cut setup from 10 to 4 weeks", **over):
    body = {"account_id": str(account), "claim": claim, "value": "4 weeks", "source_url": f"{SOURCE}/keka-thread", "named": False, **over}
    made = await api.post(URL, headers=mine, json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_an_anonymised_fact_cannot_be_approved_while_its_wording_names_the_customer(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    assert (await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "x"})).json()["named"] is True  # named unless said otherwise
    fid = await _anonymised(api, mine, theirs, account, claim="Keka cut setup from 10 to 4 weeks")
    refused = await api.post(f"{URL}/{fid}/approve", headers=theirs)
    assert refused.status_code == 422 and "names the customer" in refused.json()["detail"]
    assert (await api.patch(f"{URL}/{fid}", headers=mine, json={"claim": "A customer cut setup from 10 to 4 weeks"})).status_code == 200
    assert (await api.post(f"{URL}/{fid}/approve", headers=theirs)).status_code == 200


async def test_a_studio_run_never_gets_the_name_of_an_anonymised_customer_even_from_older_wording(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    named = (await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Keka went live in 6 weeks", "value": "6 weeks", "source_url": SOURCE})).json()["id"]
    hidden = await _anonymised(api, mine, theirs, account)
    for fid in (named, hidden):
        assert (await api.post(f"{URL}/{fid}/approve", headers=theirs)).status_code == 200
    await db_session.execute(text("UPDATE client_facts SET claim = 'Keka HR Technologies cut setup to 4 weeks', value = '4 weeks at Keka' WHERE id = :id"), {"id": hidden})  # wording from before the flag
    await db_session.commit()

    got = (await api.get(f"{URL}/for-studio?account_id={account}", headers=mine)).json()
    by_id = {f["id"]: f for f in got["facts"]}
    assert (by_id[named]["customer"], by_id[named]["named"]) == (NAME, True) and "Keka" in by_id[named]["claim"]
    secret = by_id[hidden]
    assert (secret["customer"], secret["named"], secret["source_url"]) == ("a customer", False, None)
    assert "keka" not in json.dumps(secret).lower() and secret["claim"] == "a customer cut setup to 4 weeks" and secret["value"] == "4 weeks at a customer"


async def test_the_brief_agent_payload_carries_an_anonymised_fact_without_the_customer_name(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")
    fid = await _anonymised(api, mine, theirs, account)
    assert (await api.post(f"{URL}/{fid}/approve", headers=theirs)).status_code == 200
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Pillar", "account_id": str(account), "fact_ids": [fid]})
    assert made.status_code == 201, made.text
    piece = await db_session.get(Piece, made.json()["id"])
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Pillar 1", notes=None)
    assert [f["text"].split(" (")[0] for f in got["approved_facts"]] == ["A mid-size HRTech cut setup from 10 to 4 weeks"]
    assert "keka" not in json.dumps(got["approved_facts"]).lower()


async def test_changing_the_flag_on_an_approved_fact_sends_it_back_for_approval_and_is_logged(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    fid = (await api.post(URL, headers=mine, json={"account_id": str(account), "claim": "Cut it to 6 weeks", "value": "6 weeks", "source_url": SOURCE})).json()["id"]
    assert (await api.post(f"{URL}/{fid}/approve", headers=theirs)).status_code == 200
    flipped = (await api.patch(URL + f"/{fid}", headers=mine, json={"named": False})).json()
    assert (flipped["named"], flipped["status"]) == (False, "draft")
    assert any("naming: named -> anonymised" in (e["body"] or "") for e in flipped["events"])
