"""Inside a campaign, its people narrowed to someone's (Rakesh, 4 Nov 2026): All, Mine, or by AE, SDR or the rep sending.
The counts by state follow what's picked."""
from __future__ import annotations

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import views
from gtm.platform.auth import Actor
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with


def _names(page) -> set[str]:
    return {row.prospect.name for row in page.items}


async def test_all_mine_and_by_ae_sdr_or_rep(db_session):
    rep = await rep_actor(db_session)
    sdr = await make_user(db_session, role="sdr", name="Sam Sdr", email="sam.people@beacon.li")
    other_ae = await make_user(db_session, role="ae", name="Olu Ae", email="olu.people@beacon.li")
    company = await company_for(db_session, rep)
    campaign = await sequence_with(db_session, rep, [email_step(), email_step(2)], name="Beacon 19-day")
    ours = await person(db_session, rep, company, "Dana", sdr_id=sdr)
    theirs = await person(db_session, rep, company, "Mo")
    await enrolled(db_session, rep, campaign, ours)
    await enrolled(db_session, rep, campaign, theirs)
    (await db_session.get(ProspectRecord, theirs)).assigned_to_id = other_ae
    await db_session.flush()

    everyone = await views.people(db_session, rep, campaign, None, None)
    assert _names(everyone) == {"Dana Lee", "Mo Lee"}
    by_ae = await views.people(db_session, rep, campaign, None, None, views.whose(rep, ae=[other_ae]))
    assert _names(by_ae) == {"Mo Lee"} and by_ae.counts.active + by_ae.counts.queued == 1
    assert _names(await views.people(db_session, rep, campaign, None, None, views.whose(rep, sdr=[sdr]))) == {"Dana Lee"}
    # The rep sends both, so both are theirs by rep, and both are "mine" to them.
    assert _names(await views.people(db_session, rep, campaign, None, None, views.whose(rep, rep=[rep.user_id]))) == {"Dana Lee", "Mo Lee"}
    assert _names(await views.people(db_session, rep, campaign, None, None, views.whose(rep, mine=True))) == {"Dana Lee", "Mo Lee"}
    # Sam is only Dana's SDR: Mine for Sam is Dana.
    sam = Actor(user_id=sdr, email="sam.people@beacon.li", name="Sam Sdr", role="sdr")
    assert _names(await views.people(db_session, rep, campaign, None, None, views.whose(sam, mine=True))) == {"Dana Lee"}
