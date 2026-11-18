"""Marketing assets (M2 phase 0) and their tracked links (phase 2): add and change, kinds from the picklist, marketing roles and admins only,
and a lead that comes through a tracked link keeps its utm_campaign and the asset it matched."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from gtm.modules.marketing_assets.links import add_params, slug
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/assets"


async def _who(db_session, role):
    return token_for(await make_user(db_session, role=role), role)


async def _add(api, token, **fields):
    body = {"title": "Q4 launch post", "kind": "post", "url": "https://beacon.li/blog/q4", **fields}
    return await api.post(URL, json=body, headers=bearer(token))


# ---- phase 0 -----------------------------------------------------------------------------------------------------------------------------------------

async def test_marketing_adds_lists_reads_and_changes_an_asset(api, db_session):
    mkt = await _who(db_session, "marketing")

    made = await _add(api, mkt, author_name="Priya")
    assert made.status_code == 201
    asset = made.json()
    assert asset["asset_key"] == "q4-launch-post" and asset["status"] == "draft" and asset["kind"] == "post" and asset["author_name"] == "Priya"
    again = (await _add(api, mkt, url="https://beacon.li/blog/q4-b")).json()
    assert again["asset_key"] == "q4-launch-post-2"  # a made key never collides

    listed = (await api.get(URL, headers=bearer(mkt))).json()
    assert {a["id"] for a in listed["items"]} == {asset["id"], again["id"]} and "community_card" in {k["value"] for k in listed["kinds"]}
    assert (await api.get(f"{URL}?kind=newsletter", headers=bearer(mkt))).json()["items"] == []
    assert (await api.get(f"{URL}/{asset['id']}", headers=bearer(mkt))).json()["title"] == "Q4 launch post"

    changed = await api.patch(f"{URL}/{asset['id']}", json={"status": "posted", "author_name": None, "program": "Q4"}, headers=bearer(mkt))
    assert changed.status_code == 200 and changed.json()["status"] == "posted" and changed.json()["author_name"] is None and changed.json()["program"] == "Q4"
    assert (await api.get(f"{URL}/00000000-0000-0000-0000-000000000000", headers=bearer(mkt))).status_code == 404


async def test_kind_comes_from_the_picklist_and_the_key_and_address_are_unique(api, db_session):
    admin = await _who(db_session, "admin")
    assert (await _add(api, admin, kind="podcast")).status_code == 422
    first = (await _add(api, admin, asset_key="Hero Page")).json()
    assert first["asset_key"] == "hero-page"
    assert (await _add(api, admin, asset_key="hero page", url="https://beacon.li/other")).status_code == 409
    assert (await _add(api, admin)).status_code == 409  # same address
    other = (await _add(api, admin, url=None, title="No address yet")).json()
    assert (await api.patch(f"{URL}/{other['id']}", json={"kind": "newsletter"}, headers=bearer(admin))).json()["kind"] == "newsletter"
    assert (await api.patch(f"{URL}/{other['id']}", json={"kind": "podcast"}, headers=bearer(admin))).status_code == 422
    assert (await api.patch(f"{URL}/{other['id']}", json={"url": first["url"]}, headers=bearer(admin))).status_code == 409


async def test_an_admin_added_kind_is_accepted(api, db_session):
    admin = await _who(db_session, "admin")
    from datetime import UTC, datetime

    from gtm.modules.marketing_assets.vocabulary import ENTITY
    from gtm.platform import picklists

    row = picklists.PicklistRow(entity=ENTITY, field="kind", options=[{"value": "podcast", "label": "Podcast"}, {"value": "other", "label": "Other"}], updated_at=datetime.now(UTC))
    db_session.add(row)
    await db_session.flush()
    assert (await _add(api, admin, kind="podcast")).status_code == 201
    assert (await _add(api, admin, kind="post", url="https://beacon.li/x")).status_code == 422  # no longer in the workspace's list


async def test_other_roles_are_refused_on_every_route(api, db_session):
    admin = await _who(db_session, "admin")
    asset = (await _add(api, admin)).json()
    for role in ("ae", "sdr", "finance", "agency"):
        token = await _who(db_session, role)
        calls = [
            await api.get(URL, headers=bearer(token)),
            await api.get(f"{URL}/{asset['id']}", headers=bearer(token)),
            await _add(api, token, url="https://beacon.li/leak"),
            await api.patch(f"{URL}/{asset['id']}", json={"title": "Hijack"}, headers=bearer(token)),
            await api.post(f"{URL}/{asset['id']}/tracked-link", headers=bearer(token)),
            await api.get(f"{URL}/tracked-links", headers=bearer(token)),
        ]
        assert [c.status_code for c in calls] == ([401] if role == "agency" else [403]) * 6, role  # an agency token is refused at sign-in
        assert "Q4 launch post" not in "".join(c.text for c in calls)
    assert (await api.get(URL)).status_code == 401
    assert (await api.get(URL, headers=bearer(await _who(db_session, "marketing_head")))).status_code == 200
    assert (await api.get(f"{URL}/{asset['id']}", headers=bearer(admin))).json()["title"] == "Q4 launch post"


# ---- phase 2 -----------------------------------------------------------------------------------------------------------------------------------------

def test_links_are_slugged_keep_other_parameters_and_are_idempotent():
    assert slug("  Q4  Launch!! ") == "q4-launch" and slug(None) == ""
    values = {"utm_source": "linkedin", "utm_medium": "social", "utm_campaign": "q4", "utm_content": "hero"}
    once = add_params("https://beacon.li/blog?ref=a&utm_source=OLD#top", values)
    assert once.endswith("#top") and parse_qs(urlsplit(once).query)["ref"] == ["a"] and parse_qs(urlsplit(once).query)["utm_source"] == ["linkedin"]
    assert add_params(once, values) == once


async def test_a_tracked_link_takes_its_defaults_from_the_kind(api, db_session):
    mkt = await _who(db_session, "marketing")
    post = (await _add(api, mkt, campaign="Q4 Launch")).json()
    first = (await api.post(f"{URL}/{post['id']}/tracked-link", headers=bearer(mkt))).json()
    second = (await api.post(f"{URL}/{post['id']}/tracked-link", headers=bearer(mkt))).json()
    assert first == second and first["link"] == "https://beacon.li/blog/q4?utm_source=linkedin&utm_medium=social&utm_campaign=q4-launch&utm_content=q4-launch-post"
    assert (await api.get(f"{URL}/{post['id']}", headers=bearer(mkt))).json()["utm_campaign"] == "q4-launch"  # saved, so a lead through it matches

    kit = (await _add(api, mkt, title="Kit", kind="share_kit", url="https://beacon.li/k", author_name="Asha Rao")).json()
    news = (await _add(api, mkt, title="Nov issue", kind="newsletter", url="https://beacon.li/n")).json()
    card = (await _add(api, mkt, title="Card", kind="community_card", url=None)).json()
    bulk = (await api.get(f"{URL}/tracked-links", params={"kind": "share_kit"}, headers=bearer(mkt))).json()["items"]
    assert [i["asset_id"] for i in bulk] == [kit["id"]] and "utm_source=share&utm_medium=employee" in bulk[0]["link"] and bulk[0]["utm_content"] == "kit-by-asha-rao"
    every = {i["asset_id"]: i for i in (await api.get(f"{URL}/tracked-links", headers=bearer(mkt))).json()["items"]}
    assert "utm_source=newsletter&utm_medium=email" in every[news["id"]]["link"]
    assert every[card["id"]]["link"] is None and every[card["id"]]["utm_medium"] == "community" and every[card["id"]]["reason"]


async def _key(api, admin):
    return (await api.post("/api/v2/intake/keys", json={"name": "Website", "channel": "other:Website"}, headers=bearer(admin))).json()["key"]


async def _inbox(api, admin):
    return {i["email"]: i for i in (await api.get("/api/v2/intake/leads", headers=bearer(admin))).json()["items"]}


async def test_a_lead_through_a_tracked_link_keeps_its_campaign_and_the_asset_it_matched(api, db_session):
    admin = await _who(db_session, "admin")
    post = (await _add(api, admin, campaign="Q4 Launch")).json()
    link = (await api.post(f"{URL}/{post['id']}/tracked-link", headers=bearer(admin))).json()["link"]
    send = {"X-Beacon-Key": await _key(api, admin)}

    # The form posts the page it was on; the link's tracking is read from it.
    by_link = await api.post("/api/v2/intake/leads", json={"email": "a@northwind.example", "landing_page_url": link}, headers=send)
    by_name = await api.post("/api/v2/intake/leads", json={"email": "b@northwind.example", "asset": "Q4 Launch Post"}, headers=send)
    by_campaign = await api.post("/api/v2/intake/leads", json={"email": "c@northwind.example", "utm_campaign": "Q4-Launch"}, headers=send)
    none = await api.post("/api/v2/intake/leads", json={"email": "d@northwind.example", "utm_campaign": "unknown", "asset_id": "forged"}, headers=send)
    assert [r.status_code for r in (by_link, by_name, by_campaign, none)] == [202] * 4

    items = await _inbox(api, admin)
    assert items["a@northwind.example"]["attribution"]["utm_campaign"] == "q4-launch" and items["a@northwind.example"]["attribution"]["asset_id"] == post["id"]
    assert items["b@northwind.example"]["attribution"]["asset_id"] == post["id"]
    assert items["c@northwind.example"]["attribution"]["asset_id"] == post["id"]
    assert "asset_id" not in items["d@northwind.example"]["attribution"] and items["d@northwind.example"]["status"] == "pending"


async def test_a_campaign_shared_by_two_assets_matches_neither_and_a_broken_lookup_never_costs_a_lead(api, db_session, monkeypatch):
    admin = await _who(db_session, "admin")
    await _add(api, admin, title="One", campaign="Shared", utm_campaign="shared")
    await _add(api, admin, title="Two", campaign="Shared", utm_campaign="shared", url="https://beacon.li/two")
    send = {"X-Beacon-Key": await _key(api, admin)}
    await api.post("/api/v2/intake/leads", json={"email": "a@northwind.example", "utm_campaign": "shared"}, headers=send)

    from gtm.modules.marketing_assets import match

    def broken(*args, **kwargs):
        raise RuntimeError("no table today")

    monkeypatch.setattr(match, "select", broken)
    sent = await api.post("/api/v2/intake/leads", json={"email": "b@northwind.example", "asset": "one", "utm_campaign": "shared"}, headers=send)
    items = await _inbox(api, admin)
    assert sent.status_code == 202 and sent.json()["pending"] == 1
    assert "asset_id" not in items["a@northwind.example"]["attribution"] and "asset_id" not in items["b@northwind.example"]["attribution"]


async def test_community_is_a_built_in_marketing_channel(api, db_session):
    admin = await _who(db_session, "admin")
    body = (await api.get("/api/v2/settings/fields", headers=bearer(admin))).json()
    channels = next(item for item in body if (item["entity"], item["field"]) == ("deal", "marketing_source"))
    assert "community" in {o["value"] for o in channels["options"]}
    kinds = next(item for item in body if (item["entity"], item["field"]) == ("marketing_asset", "kind"))
    assert [o["value"] for o in kinds["options"]][:2] == ["page", "post"]  # admins edit the kinds in Settings


async def test_a_lead_from_a_registered_page_matches_that_asset_by_host_and_path_and_two_assets_on_one_page_match_none(api, db_session):
    admin = await _who(db_session, "admin")
    page = (await _add(api, admin, title="Pricing page", url="https://www.beacon.li/pricing/")).json()
    send = {"X-Beacon-Key": await _key(api, admin)}
    for email, url in (("a@northwind.example", "http://beacon.li/Pricing?ref=x#top"), ("b@northwind.example", "https://beacon.li/other")):
        assert (await api.post("/api/v2/intake/leads", json={"email": email, "landing_page_url": url}, headers=send)).status_code == 202
    items = await _inbox(api, admin)
    assert items["a@northwind.example"]["attribution"]["asset_id"] == page["id"]
    assert "asset_id" not in items["b@northwind.example"]["attribution"]
