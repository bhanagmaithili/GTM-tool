"""Designation (14 Nov 2026): job titles found by their words (VP reads as vice president), picked one by one or as a rule, in a campaign's people."""
from __future__ import annotations

from gtm.modules.prospects import designation
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import views
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with


def test_fold_reads_the_vp_family_as_vice_president_and_ignores_case_and_commas():
    assert designation.fold("SVP,  Sales") == "vice president sales"
    assert designation.fold("V.P. of  Sales") == "v p of sales"  # only the written-out family folds
    assert designation.fold("Vice President, Sales") == "vice president sales"
    assert designation.fold("AVP Marketing") == "vice president marketing"


async def test_the_people_of_a_campaign_by_exact_title_or_by_words(api, db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    campaign = await sequence_with(db_session, rep, [email_step()], name="By title")
    titles = {"Ann": "Vice President, Sales", "Bo": "SVP Sales", "Cy": "VP of Marketing", "Di": "Director of Sales", "Ed": None}
    for name, title in titles.items():
        who = await person(db_session, rep, company, name)
        (await db_session.get(ProspectRecord, who)).title = title
        await enrolled(db_session, rep, campaign, who)
    await db_session.flush()

    def names(page):
        return {row.prospect.name.split()[0] for row in page.items}

    async def shown(**kw):
        return await views.people(db_session, rep, campaign, None, None, views.whose(rep, **kw))

    assert names(await shown()) == set(titles)
    assert names(await shown(designation=["vice president, sales"])) == {"Ann"}  # exactly that title, any case
    page = await shown(designation_contains="vice president")
    assert names(page) == {"Ann", "Bo", "Cy"}  # VP and SVP read as vice president
    assert page.total == 3 and page.counts.active + page.counts.queued == 3  # the counts follow
    assert names(await shown(designation_contains="vice president", designation=["Director of Sales"])) == {"Ann", "Bo", "Cy", "Di"}
    assert names(await shown(designation_contains="sales vice")) == {"Ann", "Bo"}  # all the words, in any order


async def test_the_titles_to_pick_from_with_how_many_have_each(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    campaign = await sequence_with(db_session, rep, [email_step()], name="Pick list")
    for name, title in {"Ann": "VP Sales", "Bo": "vp sales", "Cy": "Vice President Sales", "Di": "Director of Sales", "Ed": "  "}.items():
        who = await person(db_session, rep, company, name)
        (await db_session.get(ProspectRecord, who)).title = title
        await enrolled(db_session, rep, campaign, who)
    await db_session.flush()

    listed = {row.title.lower(): row.people for row in await designation.options(db_session, "vice president", campaign)}
    assert listed == {"vp sales": 2, "vice president sales": 1}  # cased and spaced alike are one; Director doesn't have the words
    assert [row.people for row in await designation.options(db_session, None, campaign)][0] == 2
    assert all(row.title.strip() for row in await designation.options(db_session, None, None))  # blank titles are not offered


async def test_prospects_accounts_and_campaigns_narrowed_by_title(api, db_session):
    from gtm.modules.sequences import service
    from tests.gtm.factories import bearer, make_account, make_user, token_for
    from tests.gtm.test_gtm_outreach import enrolled

    rep = await rep_actor(db_session)
    admin = await make_user(db_session, role="admin", name="Title Admin")
    token = bearer(token_for(admin, "admin"))
    with_vp = await make_account(db_session, name="Vp Co", domain="vpco.com", assigned_to_id=admin)
    without = await make_account(db_session, name="No Vp Co", domain="novpco.com", assigned_to_id=admin)
    campaign = await sequence_with(db_session, rep, [email_step()], name="Has a VP")
    other = await sequence_with(db_session, rep, [email_step()], name="Has none")
    from tests.gtm.factories import make_prospect

    vp = await make_prospect(db_session, with_vp, first_name="Vee", title="SVP Sales", assigned_to_id=rep.user_id)
    dir_ = await make_prospect(db_session, without, first_name="Dee", title="Director of Sales", assigned_to_id=rep.user_id)
    await enrolled(db_session, rep, campaign, vp)
    await enrolled(db_session, rep, other, dir_)
    await db_session.commit()

    prospects = (await api.get("/api/v2/prospects", params={"designation_contains": "vice president", "limit": 50}, headers=token)).json()
    assert {row["id"] for row in prospects["items"]} == {str(vp)}
    accounts = (await api.get("/api/v2/accounts", params={"designation_contains": "vice president", "limit": 50}, headers=token)).json()
    assert {row["id"] for row in accounts["items"]} == {str(with_vp)}
    exact = (await api.get("/api/v2/accounts", params={"designation": "director of sales", "limit": 50}, headers=token)).json()
    assert {row["id"] for row in exact["items"]} == {str(without)}
    chosen = (await api.post("/api/v2/accounts/campaign-people", json={"account_ids": [str(with_vp), str(without)], "designation_contains": "vice president"}, headers=token)).json()
    assert chosen["prospect_ids"] == [str(vp)] and chosen["accounts_without_people"] == 1
    names = {row.name for row in await service.list_sequences(db_session, rep, "all", None, "vice president")}
    assert names == {"Has a VP"}
