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
