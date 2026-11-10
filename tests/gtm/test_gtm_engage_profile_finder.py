"""The LinkedIn page of the person a Sales Navigator alert is about, found by a web search (Rakesh, 10 Nov 2026): Google's results first, Exa when they give nothing sure."""
from __future__ import annotations

import httpx
from sqlalchemy import select, text

from gtm.integrations import treg
from gtm.modules.linkedin_watch import profile_finder
from gtm.modules.linkedin_watch.models import EngageItemRecord
from tests.gtm.test_gtm_research import billed, treg_api
from tests.gtm.test_gtm_salesnav_both import NOW, _engage, _pair, _sync

LEAD = "https://www.linkedin.com/sales/lead/ACwAAB999,NAME_SEARCH"
PAT = "https://www.linkedin.com/in/pat-unknown-1a2b3c/"


def hit(title: str, url: str, snippet: str = "") -> dict:
    return {"title": title, "link": url, "snippet": snippet}


def test_a_result_must_be_a_profile_with_the_name_and_the_company():
    ok = profile_finder.matches
    assert ok("Pat Unknown - VP Services - Kyriba | LinkedIn", "", PAT, "Pat Unknown", "Kyriba, Inc.")
    assert ok("Pàt Unknown | LinkedIn", "VP at Kyriba · Atlanta", PAT, "Pat Unknown", "Kyriba")  # Accents, and the company in the snippet.
    assert not ok("Pat Unknown - VP - Acme | LinkedIn", "", PAT, "Pat Unknown", "Kyriba")  # Another company.
    assert not ok("Pat Smith - Kyriba | LinkedIn", "", PAT, "Pat Unknown", "Kyriba")  # Another person.
    assert not ok("Pat Unknown - Kyriba", "", "https://www.linkedin.com/company/kyriba", "Pat Unknown", "Kyriba")  # Not a person's page.
    assert not ok("Pat Unknown - Kyriba", "", "https://www.linkedin.com/sales/lead/ACwAAB", "Pat Unknown", "Kyriba")
    assert not ok("Pat - Kyriba", "", PAT, "Pat", "Kyriba")  # One word is not a name to be sure about.


async def _alert(db_session):
    ae, sdr, _ = await _pair(db_session)
    await _sync(db_session, sdr, {"key": "unknown", "type": "job_change", "detail": "Now VP Services", "person": "Pat Unknown", "person_url": LEAD})
    return ae, sdr


def _client(seen, routes):
    return treg.TregClient("tok", transport=treg_api(seen, routes))


async def test_google_s_first_good_result_becomes_the_cards_profile_and_is_marked_found(db_session):
    ae, _ = await _alert(db_session)
    seen: list[httpx.Request] = []
    routes = {"serper.web.search": billed(1000, organic=[hit("Pat Unknown - Kyriba | LinkedIn", "https://www.linkedin.com/company/kyriba"), hit("Pat Unknown - VP Services - Kyriba | LinkedIn", PAT + "?trk=x")])}
    assert await profile_finder.run(db_session, NOW, _client(seen, routes)) == 2  # The AE's card and the SDR's, one search.
    [row] = [one for one in await _engage(db_session, ae) if one.person_url == LEAD]
    assert row.profile_url == PAT.rstrip("/") and row.profile_found is True
    assert [r.url.path for r in seen] == ["/call/serper.web.search"]  # Exa was not asked.
    spent = (await db_session.execute(text("SELECT model, cost_usd FROM ai_calls WHERE feature = 'engage_profile'"))).all()
    assert [model for model, _ in spent] == ["treg:serper.web.search"]
    # Searched once: another pass asks nothing.
    assert await profile_finder.run(db_session, NOW, _client(seen, routes)) == 0 and len(seen) == 1


async def test_exa_is_asked_when_google_gave_nothing_sure(db_session):
    ae, _ = await _alert(db_session)
    seen: list[httpx.Request] = []
    routes = {
        "serper.web.search": billed(1000, organic=[hit("Pat Unknown - Acme | LinkedIn", PAT)]),
        "exa.web.search": billed(7000, results=[{"title": "Pat Unknown - VP Services - Kyriba | LinkedIn", "url": PAT}]),
    }
    assert await profile_finder.run(db_session, NOW, _client(seen, routes)) == 2
    assert [r.url.path for r in seen][-1] == "/call/exa.web.search"
    items = (await db_session.scalars(select(EngageItemRecord).where(EngageItemRecord.person_name == "Pat Unknown"))).all()
    assert [(item.found_profile_url, item.found_profile_via) for item in items] == [(PAT.rstrip("/"), "exa")] * 2


async def test_nothing_sure_leaves_the_card_as_it_was_and_is_not_searched_again(db_session):
    ae, _ = await _alert(db_session)
    seen: list[httpx.Request] = []
    routes = {"serper.web.search": billed(1000, organic=[hit("Someone Else - Kyriba | LinkedIn", PAT)]), "exa.web.search": billed(7000, results=[])}
    assert await profile_finder.run(db_session, NOW, _client(seen, routes)) == 0
    [row] = [one for one in await _engage(db_session, ae) if one.person_url == LEAD]
    assert row.profile_url is None and row.profile_found is False
    before = len(seen)
    await profile_finder.run(db_session, NOW, _client(seen, routes))
    assert len(seen) == before


async def test_a_person_the_crm_already_knows_is_not_searched(db_session):
    ae, sdr, _ = await _pair(db_session)
    await _sync(db_session, sdr, {"key": "dana", "type": "job_change", "detail": "Now VP", "person": "Dana Lee", "person_url": LEAD})
    seen: list[httpx.Request] = []
    assert await profile_finder.run(db_session, NOW, _client(seen, {})) == 0
    assert seen == []
    [row] = [one for one in await _engage(db_session, ae) if one.person_url == LEAD]
    assert row.profile_found is False  # Its own link, from the prospect, is not "found by search".


async def test_nothing_runs_without_a_treg_token(db_session, monkeypatch):
    await _alert(db_session)
    from gtm.modules.research import web

    monkeypatch.setattr(web, "client", lambda tags: None)
    assert await profile_finder.run(db_session, NOW) == 0


async def test_a_treg_refusal_stops_the_pass_without_marking_anything(db_session):
    await _alert(db_session)
    seen: list[httpx.Request] = []
    spent = httpx.Response(402, json={"error": "insufficient_balance"}, headers={"x-treg-error": "1"})
    assert await profile_finder.run(db_session, NOW, _client(seen, {"serper.web.search": spent})) == 0
    assert all(at is None for at in (await db_session.scalars(select(EngageItemRecord.found_profile_at))).all())  # Tried again once the balance is topped up.
