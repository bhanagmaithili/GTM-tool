"""Asset and author metrics (M2 phase 3): Search Console and LinkedIn uploads matched by normalised address, a re-upload replaces, unmatched rows are listed,
manual weekly numbers, the inbound-messages quick log, and marketing roles and admins only."""
from __future__ import annotations

from datetime import date

from gtm.modules.marketing_assets.metrics_parse import normalise_url, week_of
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/assets"
WEEK = "2026-11-09"  # a Monday


async def _who(db_session, role):
    return token_for(await make_user(db_session, role=role), role)


async def _asset(api, token, url, title="Big Book"):
    made = await api.post(URL, json={"title": title, "kind": "post", "url": url}, headers=bearer(token))
    assert made.status_code == 201
    return made.json()


def _csv(*lines):
    return {"file": ("pages.csv", ("\n".join(lines) + "\n").encode(), "text/csv")}


async def _upload(api, token, lines, **form):
    return await api.post(f"{URL}/metrics/upload", files=_csv(*lines), data=form, headers=bearer(token))


def _points(series, metric, source="search_console"):
    return [(p["week_start"], float(p["value"])) for p in series["points"] if p["metric"] == metric and p["source"] == source]


async def test_search_console_week_lands_on_the_matching_asset_and_a_reupload_replaces_it(api, db_session):
    mkt = await _who(db_session, "marketing")
    book = await _asset(api, mkt, "https://beacon.li/big-book")
    other = await _asset(api, mkt, "https://beacon.li/blog/q4", title="Q4 post")
    rows = [
        "Top pages,Clicks,Impressions,CTR,Position",
        "https://www.beacon.li/Big-Book/?utm_source=x#top,120,4000,3%,6.5",
        "http://beacon.li/blog/q4/,10,500,2%,12.0",
        "https://beacon.li/not-an-asset,5,100,5%,3",
        "https://beacon.li/big-book,abc,100,5%,3",
    ]
    done = await _upload(api, mkt, rows, week_start="2026-11-11")  # a Wednesday: stored as that week's Monday
    assert done.status_code == 201
    result = done.json()
    assert result["source"] == "search_console" and result["weeks"] == [WEEK] and result["rows_total"] == 4 and result["matched"] == 2
    kinds = {(u["line"], u["kind"]) for u in result["unmatched"]}
    assert kinds == {(4, "unmatched"), (5, "bad")}  # nothing dropped: the stranger page is listed, the unreadable number is reported by line
    assert "address" in next(u for u in result["unmatched"] if u["line"] == 4)["reason"]

    series = (await api.get(f"{URL}/{book['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(series, "clicks") == [(WEEK, 120.0)] and _points(series, "impressions") == [(WEEK, 4000.0)]
    assert _points(series, "ctr") == [(WEEK, 0.03)] and _points(series, "position") == [(WEEK, 6.5)]

    again = await _upload(api, mkt, ["Page,Clicks,Impressions,CTR,Position", "https://beacon.li/big-book,150,4200,3.5%,6.0"], week_start=WEEK)
    assert again.json()["matched"] == 1 and again.json()["unmatched"] == []
    series = (await api.get(f"{URL}/{book['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(series, "clicks") == [(WEEK, 150.0)]  # replaced, not doubled
    assert len([p for p in series["points"] if p["metric"] == "clicks"]) == 1
    other_series = (await api.get(f"{URL}/{other['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(other_series, "clicks") == [(WEEK, 10.0)]  # untouched by the second file

    summary = (await api.get(f"{URL}/metrics/summary?weeks=52", headers=bearer(mkt))).json()
    clicks = {a["title"]: next(m["value"] for m in a["metrics"] if m["metric"] == "clicks") for a in summary["assets"]}
    assert {k: float(v) for k, v in clicks.items()} == {"Big Book": 150.0, "Q4 post": 10.0}


async def test_preview_stores_nothing_and_a_file_without_a_week_is_refused(api, db_session):
    mkt = await _who(db_session, "marketing")
    book = await _asset(api, mkt, "https://beacon.li/big-book")
    lines = ["Page,Clicks,Impressions", "https://beacon.li/big-book,5,50"]
    seen = await _upload(api, mkt, lines, week_start=WEEK, preview="true")
    assert seen.status_code == 201 and seen.json()["preview"] is True and seen.json()["id"] is None and seen.json()["matched"] == 1
    assert (await api.get(f"{URL}/{book['id']}/metrics?weeks=52", headers=bearer(mkt))).json()["points"] == []
    assert (await _upload(api, mkt, lines)).status_code == 422  # no date column and no week given
    assert (await _upload(api, mkt, ["nothing useful here"], week_start=WEEK)).status_code == 422


async def test_daily_search_console_rows_are_added_up_per_week_and_linkedin_matches_posted_urls(api, db_session):
    mkt = await _who(db_session, "marketing_head")
    book = await _asset(api, mkt, "https://beacon.li/big-book")
    post = await _asset(api, mkt, "https://www.linkedin.com/posts/priya_launch-123", title="Launch post")
    daily = ["Date,Page,Clicks,Impressions,Position", "2026-11-09,https://beacon.li/big-book,10,100,4", "2026-11-10,https://beacon.li/big-book,30,300,8", "2026-11-17,https://beacon.li/big-book,7,70,5"]
    assert (await _upload(api, mkt, daily)).status_code == 201
    pts = (await api.get(f"{URL}/{book['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(pts, "clicks") == [(WEEK, 40.0), ("2026-11-16", 7.0)]
    assert _points(pts, "position")[0] == (WEEK, 7.0)  # weighted by impressions: (4*100 + 8*300) / 400

    li = await _upload(api, mkt, ["Post URL,Impressions,Clicks,Reactions,Comments,Reposts", "https://linkedin.com/posts/priya_launch-123/,900,40,25,4,3"], week_start=WEEK)
    assert li.json()["source"] == "linkedin" and li.json()["matched"] == 1
    series = (await api.get(f"{URL}/{post['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(series, "reactions", "linkedin") == [(WEEK, 25.0)] and _points(series, "shares", "linkedin") == [(WEEK, 3.0)]


async def test_manual_weekly_numbers_per_asset_and_author_and_the_inbound_quick_log(api, db_session):
    mkt = await _who(db_session, "marketing")
    author = await make_user(db_session, role="marketing")
    asset = await _asset(api, mkt, "https://beacon.li/big-book")
    body = {"week_start": "2026-11-12", "metrics": [{"metric": "Newsletter Opens", "value": "310"}], "note": "from Brevo", "source": "brevo"}
    made = await api.post(f"{URL}/{asset['id']}/metrics", json=body, headers=bearer(mkt))
    assert made.status_code == 201 and _points(made.json(), "newsletter_opens", "brevo") == [(WEEK, 310.0)]
    await api.post(f"{URL}/{asset['id']}/metrics", json={**body, "metrics": [{"metric": "newsletter_opens", "value": "330"}]}, headers=bearer(mkt))
    again = (await api.get(f"{URL}/{asset['id']}/metrics?weeks=52", headers=bearer(mkt))).json()
    assert _points(again, "newsletter_opens", "brevo") == [(WEEK, 330.0)]  # typing the week again replaces it

    credited = {"week_start": WEEK, "metrics": [{"metric": "reactions", "value": 12}], "author_id": str(author), "source": "linkedin"}
    assert (await api.post(f"{URL}/{asset['id']}/metrics", json=credited, headers=bearer(mkt))).status_code == 201
    assert (await api.post(f"{URL}/{asset['id']}/metrics", json={**body, "source": "tiktok"}, headers=bearer(mkt))).status_code == 422

    await api.post(f"{URL}/{asset['id']}/inbound-messages", json={"count": 2, "note": "two DMs", "week_start": WEEK}, headers=bearer(mkt))
    logged = await api.post(f"{URL}/{asset['id']}/inbound-messages", json={"count": 3, "note": "one from a CFO", "week_start": WEEK}, headers=bearer(mkt))
    msgs = [p for p in logged.json()["points"] if p["metric"] == "inbound_messages"]
    assert len(msgs) == 1 and float(msgs[0]["value"]) == 5.0 and msgs[0]["source"] == "manual" and msgs[0]["note"] == "two DMs; one from a CFO"
    assert (await api.post(f"{URL}/{asset['id']}/inbound-messages", json={"count": 0}, headers=bearer(mkt))).status_code == 422

    summary = (await api.get(f"{URL}/metrics/summary?weeks=52", headers=bearer(mkt))).json()
    assert [a["title"] for a in summary["assets"]] == ["Big Book"] and [a["author_id"] for a in summary["authors"]] == [str(author)]


async def test_other_roles_are_refused_on_every_metrics_route(api, db_session):
    admin = await _who(db_session, "admin")
    asset = await _asset(api, admin, "https://beacon.li/big-book")
    assert (await _upload(api, admin, ["Page,Clicks", "https://beacon.li/big-book,99"], week_start=WEEK)).status_code == 201
    for role in ("ae", "sdr", "finance", "agency"):
        token = await _who(db_session, role)
        calls = [
            await _upload(api, token, ["Page,Clicks", "https://beacon.li/big-book,1"], week_start=WEEK),
            await api.get(f"{URL}/metrics/uploads", headers=bearer(token)),
            await api.get(f"{URL}/metrics/summary", headers=bearer(token)),
            await api.get(f"{URL}/{asset['id']}/metrics", headers=bearer(token)),
            await api.post(f"{URL}/{asset['id']}/metrics", json={"week_start": WEEK, "metrics": [{"metric": "clicks", "value": 1}]}, headers=bearer(token)),
            await api.post(f"{URL}/{asset['id']}/inbound-messages", json={"count": 1}, headers=bearer(token)),
        ]
        assert [c.status_code for c in calls] == ([401] if role == "agency" else [403]) * 6, role  # an agency token is refused at sign-in
        assert "Big Book" not in "".join(c.text for c in calls) and "99" not in "".join(c.text for c in calls[:4])
    assert (await api.get(f"{URL}/metrics/summary")).status_code == 401
    assert (await api.get(f"{URL}/{asset['id']}/metrics", headers=bearer(admin))).json()["points"][0]["value"] is not None


def test_urls_are_normalised_and_weeks_start_on_monday():
    same = ["https://www.Beacon.li/Big-Book/?a=1#x", "http://beacon.li/big-book", "beacon.li/big-book/", "HTTPS://BEACON.LI/big-book"]
    assert {normalise_url(u) for u in same} == {"beacon.li/big-book"}
    assert normalise_url("https://beacon.li/") == "beacon.li" and normalise_url("") is None and normalise_url("not a url") is None
    assert week_of(date(2026, 11, 15)) == date(2026, 11, 9) and week_of(date(2026, 11, 9)) == date(2026, 11, 9)
