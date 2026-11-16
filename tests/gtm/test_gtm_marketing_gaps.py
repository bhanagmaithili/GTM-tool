"""Motion A gap list (M2): Search Console rows, the gap rule, branded rows out, Make brief, and who may see it."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for

GAPS, BRIEFS = "/api/v2/marketing/gaps", "/api/v2/marketing/briefs"
QUERIES = (
    "Top queries,Clicks,Impressions,CTR,Position\n"
    "ai implementation tools,10,400,2.5%,12.4\n"      # gap: position 8-30
    "what is rapid onboarding,2,300,0.6%,9.1\n"       # gap: position 8-30, and a question, so AEO
    "customer onboarding software,1,500,0.2%,4.0\n"  # gap: CTR under 1% at position <= 10
    "beacon li pricing,5,900,0.5%,6.0\n"              # branded
    "Rare Bits demo,5,900,0.5%,6.0\n"                 # branded
    "tiny volume query,0,30,0%,15\n"                  # under 50 impressions
    "top three result,80,400,20%,2.0\n"               # fine: top and clicked
    "far down query,0,900,0%,41\n"                    # position over 30
    "broken row,x,y,z,q\n"
)
PAGES = (
    "Top pages,Clicks,Impressions,CTR,Position\n"
    "https://beacon.li/blog/onboarding-guide,3,700,0.4%,7.5\n"
    "https://beacon.li/beacon-li-vs-rival,3,700,0.4%,7.5\n"  # brand in the path
)


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return user, token_for(user, role)


async def _upload(api, headers, body, name, **extra):
    return await api.post(GAPS + "/upload", files={"file": (name, body, "text/csv")}, data=extra, headers=headers)


async def test_gap_rule_branded_and_bad_rows(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    preview = await _upload(api, bearer(mkt), QUERIES, "q.csv", preview="true")
    assert preview.status_code == 201 and preview.json()["id"] is None and preview.json()["gaps"] == 3 and len(preview.json()["bad"]) == 1
    assert (await api.get(GAPS, headers=bearer(mkt))).json()["items"] == []  # a preview stores nothing

    stored = await _upload(api, bearer(mkt), QUERIES, "q.csv", as_of="2026-11-15")
    assert stored.json()["kind"] == "query" and stored.json()["rows_stored"] == 8
    await _upload(api, bearer(mkt), PAGES, "p.csv", as_of="2026-11-15")
    listing = (await api.get(GAPS, headers=bearer(mkt))).json()
    rows = {r["text"]: r for r in listing["items"]}
    assert set(rows) == {"ai implementation tools", "what is rapid onboarding", "customer onboarding software", "https://beacon.li/blog/onboarding-guide"}
    assert rows["ai implementation tools"]["reason"] == "position_8_30" and rows["ai implementation tools"]["channel"] == "SEO"
    assert rows["what is rapid onboarding"]["channel"] == "AEO"
    assert rows["customer onboarding software"]["reason"] == "low_ctr_top_10" and rows["customer onboarding software"]["owner"] == "Vinay"
    assert listing["as_of"] == "2026-11-15" and listing["has_queries"] and listing["has_pages"]
    assert [i["text"] for i in listing["items"]][:2] == ["https://beacon.li/blog/onboarding-guide", "customer onboarding software"]  # most impressions first
    only = (await api.get(GAPS + "?kind=query&channel=AEO", headers=bearer(mkt))).json()["items"]
    assert [i["text"] for i in only] == ["what is rapid onboarding"]
    assert (await _upload(api, bearer(mkt), "nothing,here\n1,2\n", "x.csv")).status_code == 422
    assert (await _upload(api, bearer(mkt), QUERIES, "q.csv", as_of="2999-01-01")).status_code == 422


async def test_newest_upload_replaces_older_one_and_make_brief_once(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    vinay = await make_user(db_session, role="marketing", name="Vinay K")
    await _upload(api, bearer(mkt), QUERIES, "old.csv", as_of="2026-10-01")
    await _upload(api, bearer(mkt), "Query,Clicks,Impressions,CTR,Position\nnew gap query,1,200,1%,10\n", "new.csv", as_of="2026-11-15")
    assert [i["text"] for i in (await api.get(GAPS, headers=bearer(mkt))).json()["items"]] == ["new gap query"]

    made = await api.post(GAPS + "/brief", json={"kind": "query", "text": "new gap query"}, headers=bearer(mkt))
    assert made.status_code == 201
    brief = made.json()
    assert (brief["source"], brief["program"], brief["channel"], brief["status"], brief["owner_id"]) == ("gap_list", "Motion A", "SEO", "idea", str(vinay))
    assert "200 impressions" in brief["goal"] and brief["due_on"]
    assert (await api.post(GAPS + "/brief", json={"kind": "query", "text": "new gap query"}, headers=bearer(mkt))).status_code == 409
    assert (await api.get(GAPS, headers=bearer(mkt))).json()["items"][0]["brief_id"] == brief["id"]
    assert (await api.post(GAPS + "/brief", json={"kind": "query", "text": "not a row"}, headers=bearer(mkt))).status_code == 404
    await api.patch(f"{BRIEFS}/{brief['id']}", json={"status": "dropped"}, headers=bearer(mkt))
    assert (await api.get(GAPS, headers=bearer(mkt))).json()["items"][0]["brief_id"] is None  # a dropped brief frees the row


async def test_gap_list_is_for_marketing_and_admins_only(api, db_session):
    for role in ("ae", "sdr", "finance"):
        _, tok = await _who(db_session, role)
        assert (await api.get(GAPS, headers=bearer(tok))).status_code == 403
        assert (await _upload(api, bearer(tok), QUERIES, "q.csv")).status_code == 403
        assert (await api.post(GAPS + "/brief", json={"kind": "query", "text": "x"}, headers=bearer(tok))).status_code == 403
    assert (await api.get(GAPS)).status_code == 401
