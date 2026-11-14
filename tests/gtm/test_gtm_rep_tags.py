"""Rep tags (R13, 14 Nov 2026): private or shared; an account's tag reaches its people, including later ones; one person can come off it alone."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _make(api, token, name, shared=False):
    response = await api.post("/api/v2/tags", json={"name": name, "shared": shared}, headers=token)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _on(api, token, accounts=(), prospects=()):
    response = await api.post("/api/v2/tags/on", json={"account_ids": [str(a) for a in accounts], "prospect_ids": [str(p) for p in prospects]}, headers=token)
    assert response.status_code == 200, response.text
    return response.json()


def _names(tags):
    return sorted((t["name"], t["inherited"]) for t in tags)


async def test_private_tags_stay_private_and_shared_ones_are_the_owners_to_change(api, db_session):
    ann = await make_user(db_session, role="ae", name="Ann Tag")
    bob = await make_user(db_session, role="sdr", name="Bob Tag")
    boss = await make_user(db_session, role="admin", name="Boss Tag")
    a, b, c = (bearer(token_for(u, r)) for u, r in ((ann, "ae"), (bob, "sdr"), (boss, "admin")))
    mine = await _make(api, a, "Warm intro")
    team = await _make(api, a, "Q4 push", shared=True)
    assert [t["name"] for t in (await api.get("/api/v2/tags", headers=b)).json()] == ["Q4 push"]  # Bob never sees Ann's private tag
    assert (await api.post("/api/v2/tags", json={"name": "warm INTRO"}, headers=a)).status_code == 409
    assert (await _make(api, b, "Warm intro"))  # two reps may use the same private name
    assert (await api.post(f"/api/v2/tags/{mine}/apply", json={}, headers=b)).status_code == 404
    assert (await api.post(f"/api/v2/tags/{team}/apply", json={}, headers=b)).status_code == 200  # the team may use a shared tag on records
    assert (await api.patch(f"/api/v2/tags/{team}", json={"name": "Hijack"}, headers=b)).status_code == 403
    assert (await api.patch(f"/api/v2/tags/{team}", json={"name": "Q4 focus"}, headers=c)).status_code == 200  # an admin may edit a shared one
    assert (await api.patch(f"/api/v2/tags/{mine}", json={"name": "Nope"}, headers=c)).status_code == 404  # but never reads a private one
    assert (await api.patch(f"/api/v2/tags/{mine}", json={"shared": True}, headers=a)).status_code == 200
    assert {t["name"] for t in (await api.get("/api/v2/tags", headers=b)).json()} == {"Warm intro", "Q4 focus"}


async def test_an_accounts_tag_reaches_its_people_and_one_can_come_off_alone(api, db_session):
    ann = await make_user(db_session, role="ae", name="Ann Inherit")
    token = bearer(token_for(ann, "ae"))
    account = await make_account(db_session, name="Tagged Co", domain="taggedco.com", assigned_to_id=ann)
    first = await make_prospect(db_session, account, first_name="One")
    second = await make_prospect(db_session, account, first_name="Two")
    await db_session.commit()
    tag = await _make(api, token, "Priority")

    assert (await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(account)]}, headers=token)).json() == {"added": 1, "already": 0, "cleared_exclusions": 0}
    later = await make_prospect(db_session, account, first_name="Late")  # added after the tag
    await db_session.commit()
    seen = await _on(api, token, [account], [first, second, later])
    assert _names(seen["accounts"][str(account)]) == [("Priority", False)]
    assert all(_names(seen["prospects"][str(p)]) == [("Priority", True)] for p in (first, second, later))

    removed = (await api.post(f"/api/v2/tags/{tag}/remove", json={"prospect_ids": [str(second)]}, headers=token)).json()
    assert removed == {"removed": 0, "excluded": 1}
    seen = await _on(api, token, prospects=[first, second])
    assert seen["prospects"][str(second)] == [] and _names(seen["prospects"][str(first)]) == [("Priority", True)]

    # Off the account: everyone else comes off with it, and the exclusion is remembered.
    assert (await api.post(f"/api/v2/tags/{tag}/remove", json={"account_ids": [str(account)]}, headers=token)).json()["removed"] == 1
    assert (await _on(api, token, prospects=[first]))["prospects"][str(first)] == []
    ask = (await api.post(f"/api/v2/tags/{tag}/preview", json={"account_ids": [str(account)]}, headers=token)).json()
    assert ask == {"accounts": 1, "already_tagged": 0, "people_excluded": 1}
    await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(account)]}, headers=token)  # leave out those taken off before
    assert (await _on(api, token, prospects=[second]))["prospects"][str(second)] == []
    await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(account)], "include_excluded": True}, headers=token)
    assert _names((await _on(api, token, prospects=[second]))["prospects"][str(second)]) == [("Priority", True)]

    # Tagging one person on purpose clears their exclusion too.
    await api.post(f"/api/v2/tags/{tag}/remove", json={"prospect_ids": [str(first)]}, headers=token)
    assert (await _on(api, token, prospects=[first]))["prospects"][str(first)] == []
    await api.post(f"/api/v2/tags/{tag}/apply", json={"prospect_ids": [str(first)]}, headers=token)
    assert _names((await _on(api, token, prospects=[first]))["prospects"][str(first)]) == [("Priority", False)]


async def test_other_reps_see_only_shared_tags_on_a_record(api, db_session):
    ann = await make_user(db_session, role="ae", name="Ann Seen")
    bob = await make_user(db_session, role="ae", name="Bob Seen")
    a, b = bearer(token_for(ann, "ae")), bearer(token_for(bob, "ae"))
    account = await make_account(db_session, name="Seen Co", domain="seenco.com", assigned_to_id=ann)
    person = await make_prospect(db_session, account, first_name="Pat")
    await db_session.commit()
    private, shared = await _make(api, a, "Mine only"), await _make(api, a, "For all", shared=True)
    for tag in (private, shared):
        await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(account)]}, headers=a)
    assert [t["name"] for t in (await _on(api, a, [account]))["accounts"][str(account)]] == ["For all", "Mine only"]
    assert [t["name"] for t in (await _on(api, b, [account], [person]))["accounts"][str(account)]] == ["For all"]
    assert _names((await _on(api, b, prospects=[person]))["prospects"][str(person)]) == [("For all", True)]
    # A shared tag is the team's to use on records; only its owner (or an admin) renames or deletes it.
    other = await make_account(db_session, name="Bobs Co", domain="bobsco.com", assigned_to_id=bob)
    await db_session.commit()
    assert (await api.post(f"/api/v2/tags/{shared}/apply", json={"account_ids": [str(other)]}, headers=b)).json()["added"] == 1
    assert (await api.post(f"/api/v2/tags/{private}/apply", json={"account_ids": [str(other)]}, headers=b)).status_code == 404
    assert (await api.post(f"/api/v2/tags/{shared}/remove", json={"account_ids": [str(other)]}, headers=b)).json()["removed"] == 1
    assert (await api.patch(f"/api/v2/tags/{shared}", json={"name": "Mine now"}, headers=b)).status_code == 403
    assert (await api.delete(f"/api/v2/tags/{shared}", headers=b)).status_code == 403
    assert (await api.delete(f"/api/v2/tags/{shared}", headers=a)).status_code == 204
    assert (await _on(api, a, [account]))["accounts"][str(account)][0]["name"] == "Mine only"


async def test_lists_cut_by_tag_see_only_tags_the_viewer_may_use(api, db_session):
    from gtm.modules.sequences import service, views
    from tests.gtm.test_gtm_outreach import email_step, enrolled, rep_actor, sequence_with

    ann = await make_user(db_session, role="admin", name="Ann Filter")
    bob = await make_user(db_session, role="admin", name="Bob Filter")
    a, b = bearer(token_for(ann, "admin")), bearer(token_for(bob, "admin"))
    tagged = await make_account(db_session, name="Tagged List Co", domain="taggedlist.com", assigned_to_id=ann)
    plain = await make_account(db_session, name="Plain List Co", domain="plainlist.com", assigned_to_id=ann)
    via = await make_prospect(db_session, tagged, first_name="Via", assigned_to_id=ann)
    off = await make_prospect(db_session, tagged, first_name="Off", assigned_to_id=ann)
    own = await make_prospect(db_session, plain, first_name="Own", assigned_to_id=ann)
    other = await make_prospect(db_session, plain, first_name="Other", assigned_to_id=ann)
    await db_session.commit()
    tag = await _make(api, a, "Hot")
    await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(tagged)], "prospect_ids": [str(own)]}, headers=a)
    await api.post(f"/api/v2/tags/{tag}/remove", json={"prospect_ids": [str(off)]}, headers=a)

    async def people(headers, **params):
        response = await api.get("/api/v2/prospects", params={"limit": 50, "mine": "false", **params}, headers=headers)
        assert response.status_code == 200, response.text
        return {row["id"] for row in response.json()["items"]}

    assert await people(a, tag=tag) == {str(via), str(own)}  # via the account, or tagged itself; Off was taken off; Other never had it
    assert await people(b, tag=tag) == set()  # Bob can't use Ann's private tag
    await api.patch(f"/api/v2/tags/{tag}", json={"shared": True}, headers=a)
    assert await people(b, tag=tag) == {str(via), str(own)}

    accounts = (await api.get("/api/v2/accounts", params={"limit": 50, "tag": tag}, headers=a)).json()
    assert {row["id"] for row in accounts["items"]} == {str(tagged)}  # the account itself carries it; Plain's person tag is for Prospects

    rep = await rep_actor(db_session)
    campaign = await sequence_with(db_session, rep, [email_step()], name="Tag list")
    for person in (via, off, own):
        (await db_session.get(__import__("gtm.modules.prospects.models", fromlist=["ProspectRecord"]).ProspectRecord, person)).assigned_to_id = rep.user_id
        await enrolled(db_session, rep, campaign, person)
    await db_session.commit()
    from gtm.modules.rep_tags.models import TagRecord

    (await db_session.get(TagRecord, __import__("uuid").UUID(tag))).shared = True
    await db_session.commit()
    page = await views.people(db_session, rep, campaign, None, None, views.whose(rep, tag=[__import__("uuid").UUID(tag)]))
    assert {row.prospect.name.split()[0] for row in page.items} == {"Via", "Own"} and page.total == 2


async def test_the_accounts_csv_names_my_tags_and_the_shared_ones_never_someone_elses_private_tag(api, db_session):
    import csv
    import io

    ann = await make_user(db_session, role="admin", name="Ann Csv")
    bob = await make_user(db_session, role="admin", name="Bob Csv")
    a, b = bearer(token_for(ann, "admin")), bearer(token_for(bob, "admin"))
    account = await make_account(db_session, name="Csv Co", domain="csvco.com", assigned_to_id=ann)
    await db_session.commit()
    mine, secret, team = await _make(api, a, "Ann only"), await _make(api, b, "Bob secret"), await _make(api, a, "Team tag", shared=True)
    for tag, headers in ((mine, a), (team, a), (secret, b)):
        await api.post(f"/api/v2/tags/{tag}/apply", json={"account_ids": [str(account)]}, headers=headers)

    async def tags_in_csv(headers):
        response = await api.post("/api/v2/accounts/export", json={"ids": [str(account)]}, params={"mine": "false"}, headers=headers)
        assert response.status_code == 200, response.text
        rows = list(csv.DictReader(io.StringIO(response.text.lstrip("﻿"))))
        return rows[0]["Tags"]

    assert sorted((await tags_in_csv(a)).split("; ")) == ["Ann only", "Team tag"]
    assert sorted((await tags_in_csv(b)).split("; ")) == ["Bob secret", "Team tag"]


async def test_a_deactivated_reps_private_tags_go_after_30_days_and_shared_ones_stay(api, db_session, monkeypatch):
    from datetime import timedelta

    from sqlalchemy import select, update

    from gtm.modules.rep_tags import sweep
    from gtm.modules.rep_tags.models import TagRecord
    from gtm.platform.identity import UserRecord
    from gtm.platform.types import utc_now_naive

    from gtm.platform.config import get_settings

    leaver = await make_user(db_session, role="ae", name="Leaver Tag")
    stayer = await make_user(db_session, role="ae", name="Stayer Tag")
    token_l, token_s = bearer(token_for(leaver, "ae")), bearer(token_for(stayer, "ae"))
    private, shared, kept = await _make(api, token_l, "Leaver private"), await _make(api, token_l, "Leaver shared", shared=True), await _make(api, token_s, "Stayer private")
    now = utc_now_naive()
    await db_session.execute(update(UserRecord).where(UserRecord.id == leaver).values(is_active=False))
    await db_session.commit()

    async def names():
        return {t.name for t in (await db_session.scalars(select(TagRecord))).all() if t.name.endswith(("private", "shared"))}

    # Shipped off: it deletes data, so with the setting off nothing is marked or removed, even long after.
    assert await sweep.run(db_session, now + timedelta(days=90), every_hour=False) == 0
    assert "Leaver private" in await names()
    monkeypatch.setattr(get_settings(), "rep_tags_cleanup_enabled", True)
    assert await sweep.run(db_session, now, every_hour=False) == 0  # first seen deactivated: marked, kept
    assert "Leaver private" in await names()
    assert await sweep.run(db_session, now + timedelta(days=29), every_hour=False) == 0
    assert await sweep.run(db_session, now + timedelta(days=31), every_hour=False) == 1
    assert await names() == {"Leaver shared", "Stayer private"}
    assert (await api.get("/api/v2/tags", headers=token_s)).json()  # the team still sees the shared one
    # A rep who comes back before 30 days keeps theirs.
    await db_session.execute(update(UserRecord).where(UserRecord.id == stayer).values(is_active=False))
    await db_session.commit()
    await sweep.run(db_session, now, every_hour=False)
    await db_session.execute(update(UserRecord).where(UserRecord.id == stayer).values(is_active=True))
    await db_session.commit()
    assert await sweep.run(db_session, now + timedelta(days=40), every_hour=False) == 0
    assert "Stayer private" in await names()
    assert private and shared and kept
