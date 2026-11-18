"""A case study's Results "Source" cells cite approved facts by id; the piece detail names each fact so the Preview can show words, not an id. Display only: the draft text is never changed."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import text

from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content import fact_names
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES = "/api/v2/content-pieces"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


def _fact(db_session, claim="Cut onboarding from 14 to 6 weeks", value="6 weeks", named=True, customer="Acme Corp") -> uuid.UUID:
    fact = Fact(id=uuid.uuid4(), customer_name=customer, named=named, claim=claim, value=value, kind="number", status="approved")
    db_session.add(fact)
    return fact.id


def _case_study(*sources: str) -> str:
    return json.dumps({"named": False, "client_label": "A UK software provider", "headline": "Faster onboarding", "snapshot": {"industry": "Software"}, "challenge": "Slow.", "what_beacon_did": "Automated it.",
                       "results": [{"metric": "Onboarding", "value": "6 weeks", "source": s} for s in sources]})


async def _piece(api, headers, body: str) -> dict:
    made = await api.post(PIECES, headers=headers, json={"title": "Case study", "kind": "case_study", "body": body})
    assert made.status_code in (200, 201), made.text
    return (await api.get(f"{PIECES}/{made.json()['id']}", headers=headers)).json()


async def test_a_source_cell_is_named_by_what_the_fact_says(api, db_session):
    _, mine = await _marketer(db_session)
    fact = _fact(db_session)
    await db_session.flush()
    seen = await _piece(api, mine, _case_study(f"S:fact:{fact}"))
    assert seen["fact_names"] == {str(fact): "Cut onboarding from 14 to 6 weeks (6 weeks)"}
    assert f"S:fact:{fact}" in seen["body"]  # the stored draft is exactly what was written


async def test_an_id_that_is_not_a_fact_and_a_draft_with_no_ids_name_nothing(api, db_session):
    _, mine = await _marketer(db_session)
    assert (await _piece(api, mine, _case_study(f"S:fact:{uuid.uuid4()}")))["fact_names"] == {}
    assert (await _piece(api, mine, "Plain words, no sources."))["fact_names"] == {}


async def test_several_ids_in_one_cell_and_a_bare_id_are_all_named(api, db_session):
    _, mine = await _marketer(db_session)
    first, second = _fact(db_session, claim="Went live in 4 weeks", value=None), _fact(db_session, claim="Saved 120 hours", value="120 hours")
    await db_session.flush()
    seen = await _piece(api, mine, _case_study(f"S:fact:{first}, S:fact:{second}", str(second)))
    assert seen["fact_names"] == {str(first): "Went live in 4 weeks", str(second): "Saved 120 hours (120 hours)"}


async def test_an_anonymised_fact_never_shows_its_customers_name(api, db_session):
    _, mine = await _marketer(db_session)
    fact = _fact(db_session, claim="Acme Corp cut setup to 4 weeks", value="4 weeks", named=False)
    await db_session.flush()
    seen = await _piece(api, mine, _case_study(f"S:fact:{fact}"))
    assert "Acme" not in seen["fact_names"][str(fact)]


async def test_a_long_wording_is_cut_to_a_name(api, db_session):
    _, mine = await _marketer(db_session)
    fact = _fact(db_session, claim="Reduced the time to first value " + "for every new customer " * 20, value=None)
    await db_session.flush()
    name = (await _piece(api, mine, _case_study(f"S:fact:{fact}")))["fact_names"][str(fact)]
    assert len(name) <= fact_names.MAX_LEN and name.endswith("…")


def test_ids_in_keeps_each_id_once_in_order_and_is_capped():
    first, second = uuid.uuid4(), uuid.uuid4()
    assert fact_names.ids_in(f"[S:fact:{first}] and S:fact:{second} and again {first}") == [first, second]
    assert fact_names.ids_in(None) == [] and fact_names.ids_in("no ids here") == []
    many = " ".join(str(uuid.uuid4()) for _ in range(fact_names.MAX_IDS + 10))
    assert len(fact_names.ids_in(many)) == fact_names.MAX_IDS


async def test_ae_sdr_partnerships_and_viewer_cannot_read_it_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    fact = _fact(db_session)
    await db_session.flush()
    pid = (await _piece(api, mine, _case_study(f"S:fact:{fact}")))["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, MARKETING, {workspace.HEADER: "partner"}):
            auth = {**bearer(token_for(user, role)), **headers}
            assert (await api.get(f"{PIECES}/{pid}", headers=auth)).status_code == 403, (role, headers)
