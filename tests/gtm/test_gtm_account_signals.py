"""Account signals: Recotap intent and journey on the list and the record, news, research, warm intros, notes and the Zippy ID."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_prospect, make_user, token_for


async def _recotap(db_session, account, **values):
    now = utc_now_naive()
    domain = f"{uuid.uuid4().hex[:10]}.example"  # one row per domain, as Recotap keys them
    return await insert_row(db_session, "recotap_accounts", company_id=account, domain=domain, created_at=now, updated_at=now, **values)


async def _ids(api, token, **params) -> list[str]:
    response = await api.get("/api/v2/accounts", params={"q": "Signal", **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


async def test_the_list_reads_recotap_intent_journey_and_the_last_touch(api, db_session):
    token = token_for(await make_user(db_session))
    now = utc_now_naive()
    hot, warm, quiet = [await make_account(db_session, name=f"Signal {n}") for n in ("Hot", "Warm", "Quiet")]
    # Two rows for one account (two domains): the best score and the furthest stage win, a deal's stage first.
    await _recotap(db_session, hot, score=0, journey_stage="Consideration")
    await _recotap(db_session, hot, score=80, journey_stage="Aware", crm_journey_stage="Opportunity")
    await _recotap(db_session, warm, score=50, journey_stage="Aware")
    await add_activity(db_session, type="call", contact_id=await make_prospect(db_session, hot), created_at=now - timedelta(hours=2))
    await add_activity(db_session, type="email", contact_id=await make_prospect(db_session, warm), created_at=now - timedelta(days=30))

    items = {item["name"]: item for item in (await api.get("/api/v2/accounts", params={"q": "Signal"}, headers=bearer(token))).json()["items"]}

    assert (items["Signal Hot"]["intent_score"], items["Signal Hot"]["intent"], items["Signal Hot"]["journey_stage"]) == (80, "hot", "Opportunity")
    assert (items["Signal Warm"]["intent_score"], items["Signal Warm"]["journey_stage"]) == (50, "Aware")
    assert items["Signal Quiet"]["intent_score"] is None and items["Signal Quiet"]["last_touch_at"] is None
    assert await _ids(api, token, intent=["hot"]) == [str(hot)]
    assert await _ids(api, token, intent=["__empty__"]) == [str(quiet)]
    assert await _ids(api, token, journey=["Opportunity"]) == [str(hot)]
    assert await _ids(api, token, touched="never") == [str(quiet)]
    assert await _ids(api, token, touched="quiet") == [str(warm)]
    assert await _ids(api, token, sort="touched_asc") == [str(quiet), str(warm), str(hot)]
    assert (await _ids(api, token, sort="intent_desc"))[:2] == [str(hot), str(warm)]
    # Each chip leaves out its own filter, so the journey counts don't collapse to the chosen stage.
    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Signal", "journey": ["Aware"]}, headers=bearer(token))).json()
    assert (summary["total"], summary["intent_warm"], summary["never_touched"]) == (1, 1, 0)
    assert {row["stage"]: row["count"] for row in summary["journey"]}["Opportunity"] == 1


async def test_signals_bring_recotap_news_research_and_warm_intros_together(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Intro Co")
    await db_session.execute(
        text("UPDATE companies SET intent_signals = CAST(:signals AS jsonb) WHERE id = :id"),
        {"id": account, "signals": '{"generated_signals": {"positive": [{"label": "PS hiring", "value": "Hiring 12 implementation consultants"}], "negative": []}, "generated_classification": "Target"}'},
    )
    await _recotap(db_session, account, score=74, journey_stage="Consideration", website_intent_score=61, g2_intent_score=12, source="seed")
    await insert_row(db_session, "signals", company_id=account, signal_type="funding", source="google_news", title="Intro Co raises Series C", url="https://news.example/c")
    cfo = await make_prospect(db_session, account, first_name="Cara", last_name="Fin", title="CFO")
    angel = await insert_row(db_session, "angel_investors", name="Ada Angel", current_role="Partner", current_company="Seed Fund")
    await insert_row(db_session, "angel_mappings", contact_id=cfo, company_id=account, angel_investor_id=angel, strength=4, rank=1, connection_path="Board seat together")

    body = (await api.get(f"/api/v2/accounts/{account}/signals", headers=bearer(token))).json()

    assert body["recotap"] | {"synced_at": None, "last_activity_at": None} == {
        "score": 74, "engagement": "hot", "journey_stage": "Consideration", "journey_source": "recotap", "recotap_stage": "Consideration",
        "icp_fit": None, "website": 61, "g2": 12, "bombora": None, "advertising": None, "last_activity_at": None, "synced_at": None, "sample": True,
    }  # fmt: skip
    assert [news["title"] for news in body["news"]] == ["Intro Co raises Series C"]
    assert body["research"]["positive"] == [{"label": "PS hiring", "detail": "Hiring 12 implementation consultants"}]
    assert body["research"]["classification"] == "Target"
    intro = body["warm_intros"][0]
    assert (intro["through"], intro["through_role"], intro["to"]["name"], intro["strength"]) == ("Ada Angel", "Partner at Seed Fund", "Cara Fin", 4)


async def test_the_account_timeline_shows_its_own_notes_and_log(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Noted Co")
    at = (utc_now_naive() - timedelta(minutes=5)).isoformat()
    log = f'{{"activity_log": [{{"action": "note", "message": "Champion moved to the CFO org", "actor_name": "Sam", "at": "{at}"}}, {{"action": "assigned", "message": "AE set to Ari", "at": "{at}"}}]}}'
    await db_session.execute(text("UPDATE companies SET enrichment_cache = CAST(:log AS jsonb) WHERE id = :id"), {"id": account, "log": log})

    items = (await api.get(f"/api/v2/timeline/accounts/{account}", headers=bearer(token))).json()["items"]

    assert [(item["kind"], item["title"]) for item in items] == [("account_log", "AE set to Ari"), ("note", "Note by Sam")]
    assert items[1]["body"] == "Champion moved to the CFO org"


async def test_opening_an_account_gives_it_a_zippy_id_once_without_touching_its_version(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    first = await make_account(db_session, name="Zip & Co", email_cc_alias=None)
    second = await make_account(db_session, name="Zip Co", email_cc_alias=None)

    opened = (await api.get(f"/api/v2/accounts/{first}", headers=bearer(token))).json()
    again = (await api.get(f"/api/v2/accounts/{first}", headers=bearer(token))).json()
    await api.get(f"/api/v2/accounts/{second}", headers=bearer(token))
    edited = await api.patch(f"/api/v2/accounts/{first}", json={"version": opened["version"], "why_now": "Hiring"}, headers=bearer(token))

    aliases = dict((await db_session.execute(text("SELECT id, email_cc_alias FROM companies WHERE id IN (:a, :b)"), {"a": first, "b": second})).all())
    assert (aliases[first], aliases[second]) == ("zip-co", "zip-co-2")
    # The page edits against the version it was shown, which already counts the new ID.
    assert opened["version"] == again["version"] and edited.status_code == 200
    history = (await api.get(f"/api/v2/accounts/{first}/history", headers=bearer(token))).json()
    assert all("email_cc_alias" not in (entry.get("changes") or {}) for entry in history)
