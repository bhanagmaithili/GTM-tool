"""A phone that only gives a default zone (an Australian mobile) is not overruled by a company HQ in another country (Rahul Kulkarni, +61, Duck Creek in Boston), and the repair puts right the guesses that were."""
from __future__ import annotations

from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import infer_timezone_with_source
from gtm.tools import repair_phone_zones
from tests.gtm.factories import make_account, make_prospect

AU_MOBILE = "+61478407690"


def test_an_hq_in_another_country_does_not_overrule_the_phone_country():
    assert infer_timezone_with_source(phone=AU_MOBILE, company_hq="Boston, USA", company_region="US") == ("Australia/Sydney", "fallback")


def test_an_hq_inside_the_phone_country_still_refines_it_and_a_us_number_is_unchanged():
    assert infer_timezone_with_source(phone=AU_MOBILE, company_hq="Perth, Australia") == ("Australia/Perth", "inferred")
    assert infer_timezone_with_source(phone="+12125550147", company_hq="Boston, USA") == ("America/New_York", "inferred")


async def test_the_repair_fixes_a_guessed_zone_the_phone_rules_out_and_leaves_the_rest(db_session):
    boston = await make_account(db_session, name="Duck Creek", headquarters="Boston, USA", region="US")
    wrong = await make_prospect(db_session, boston, phone=AU_MOBILE, timezone="America/New_York", timezone_source=zone_trust.INFERRED)
    set_by_hand = await make_prospect(db_session, boston, phone=AU_MOBILE, timezone="America/New_York", timezone_source=zone_trust.VERIFIED)
    already_right = await make_prospect(db_session, boston, phone=AU_MOBILE, timezone="Australia/Melbourne", timezone_source=zone_trust.INFERRED)
    other_country = await make_prospect(db_session, boston, phone="+442071234567", timezone="America/New_York", timezone_source=zone_trust.INFERRED)
    await db_session.flush()

    dry = await repair_phone_zones.run(db_session, apply=False)
    assert "1 of 2 prospects" in dry[0] and "dry run" in dry[0]
    assert (await db_session.get(ProspectRecord, wrong)).timezone == "America/New_York"  # a dry run changes nothing

    await repair_phone_zones.run(db_session, apply=True)
    fixed = await db_session.get(ProspectRecord, wrong)
    assert (fixed.timezone, fixed.timezone_source) == ("Australia/Sydney", zone_trust.FALLBACK)
    assert (await db_session.get(ProspectRecord, set_by_hand)).timezone == "America/New_York"
    assert (await db_session.get(ProspectRecord, already_right)).timezone == "Australia/Melbourne"
    assert (await db_session.get(ProspectRecord, other_country)).timezone == "America/New_York"  # another country code is not in this run's scope
