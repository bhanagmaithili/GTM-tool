"""B17-2: a lead's utm_campaign names the campaign it came from."""
from gtm.modules.marketing_briefs.campaign_models import CampaignRecord
from gtm.modules.marketing_briefs.lead_match import with_campaign


async def test_utm_campaign_names_the_campaign(db_session):
    db_session.add(CampaignRecord(name="Reddit Q4", campaign_key="reddit-q4"))
    await db_session.commit()
    got = await with_campaign(db_session, {"utm_campaign": "Reddit-Q4"})
    assert got["campaign"] == "Reddit Q4" and got["campaign_id"]


async def test_no_match_or_named_campaign_changes_nothing(db_session):
    assert await with_campaign(db_session, {"utm_campaign": "nothing"}) == {"utm_campaign": "nothing"}
    db_session.add(CampaignRecord(name="Reddit Q4", campaign_key="reddit-q4"))
    await db_session.commit()
    own = {"utm_campaign": "reddit-q4", "campaign": "Mine"}
    assert await with_campaign(db_session, own) == own
