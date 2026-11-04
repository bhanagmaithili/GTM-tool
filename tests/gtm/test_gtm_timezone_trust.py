"""Time zone trust (spec 53.6): verified, inferred or fallback; a fallback is "Time zone unknown", and unknown never blocks a call."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from gtm.modules.prospects import repo, zone_trust, zones
from gtm.modules.prospects.commands import refresh_derived
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import infer_timezone_with_source
from gtm.tools import repair_timezones
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

TUESDAY = datetime(2026, 11, 3, 19, 0)  # 2:00 pm in New York
UNPLACED = min(zone_trust.FALLBACK_AREA_CODES)  # a +1 area code the table can't place
GUESS_PHONE = f"+1{UNPLACED}5550147"
NEW_YORK_PHONE = "+12125550147"


async def _sources(session, ids) -> dict:
    rows = (await session.execute(select(ProspectRecord.id, zone_trust.source_sql(ProspectRecord)).where(ProspectRecord.id.in_(ids)))).all()
    return dict(rows)


def test_a_default_guess_is_a_fallback_and_real_evidence_is_inferred():
    assert infer_timezone_with_source(phone=GUESS_PHONE) == ("America/New_York", "fallback")
    assert infer_timezone_with_source(phone=NEW_YORK_PHONE) == ("America/New_York", "inferred")
    assert infer_timezone_with_source(phone=None, contact_location="Austin, TX") == ("America/Chicago", "inferred")
    assert infer_timezone_with_source(phone=None) == (None, None)


async def test_older_values_are_labelled_by_one_rule_in_python_and_sql(db_session):
    account = await make_account(db_session, name="Legacyco")
    guessed = await make_prospect(db_session, account, timezone="America/New_York", phone=GUESS_PHONE)
    placed = await make_prospect(db_session, account, timezone="America/New_York", phone=NEW_YORK_PHONE)
    chosen = await make_prospect(db_session, account, timezone="America/New_York", phone=GUESS_PHONE, enrichment_data={"_provenance": {"timezone": {"source": "manual"}}})
    empty = await make_prospect(db_session, account, timezone=None)
    stored = await make_prospect(db_session, account, timezone="Europe/London", timezone_source="fallback")
    expected = {guessed: "fallback", placed: "inferred", chosen: "verified", empty: None, stored: "fallback"}
    assert await _sources(db_session, list(expected)) == expected
    for person_id, source in expected.items():
        assert zone_trust.source_of(await db_session.get(ProspectRecord, person_id)) == source


async def test_a_zone_set_by_hand_is_verified_and_a_new_number_doesnt_change_it(db_session, api):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Handco")
    person = await make_prospect(db_session, account, phone=GUESS_PHONE, timezone="America/New_York", timezone_source="fallback", version=1, sdr_id=rep)
    await db_session.commit()
    headers = bearer(token_for(rep, "sdr"))
    saved = await api.patch(f"/api/v2/prospects/{person}", json={"version": 1, "timezone": "America/Denver"}, headers=headers)
    assert saved.status_code == 200 and saved.json()["timezone_source"] == "verified"
    moved = await api.patch(f"/api/v2/prospects/{person}", json={"version": saved.json()["version"], "phone": NEW_YORK_PHONE}, headers=headers)
    assert moved.json()["timezone"] == "America/Denver" and moved.json()["timezone_source"] == "verified"


async def test_inference_replaces_a_guess_but_never_a_trusted_zone_with_one(db_session):
    account = await make_account(db_session, name="Inferco")
    contact = await db_session.get(ProspectRecord, await make_prospect(db_session, account, phone=GUESS_PHONE, timezone=None))
    refresh_derived(contact, None, {"phone"}, explicit_timezone=False)
    assert (contact.timezone, contact.timezone_source) == ("America/New_York", "fallback")
    contact.phone = NEW_YORK_PHONE
    refresh_derived(contact, None, {"phone"}, explicit_timezone=False)
    assert (contact.timezone, contact.timezone_source) == ("America/New_York", "inferred")
    contact.timezone, contact.timezone_source, contact.phone = "Europe/London", "inferred", GUESS_PHONE
    refresh_derived(contact, None, {"phone"}, explicit_timezone=False)
    assert (contact.timezone, contact.timezone_source) == ("Europe/London", "inferred")  # a guess never replaces evidence


async def _listed(session, regions=(), open_now=False) -> set:
    matched = await zones.matching(session, tuple(regions), open_now, TUESDAY)
    rows, _ = await repo.list_page(session, repo.ProspectFilters(zone_names=matched[0] if matched else None, zone_unknown=bool(matched and matched[1])), "recent", 500, 0)
    return {row[0].id for row in rows}


async def test_a_guess_is_unknown_in_the_filter_and_the_count_and_never_in_working_hours(db_session, api):
    account = await make_account(db_session, name="Filterco")
    guessed = await make_prospect(db_session, account, timezone="America/New_York", phone=GUESS_PHONE)
    placed = await make_prospect(db_session, account, timezone="America/New_York", phone=NEW_YORK_PHONE)
    empty = await make_prospect(db_session, account, timezone=None)
    mine = {guessed, placed, empty}
    assert await _listed(db_session, ["unknown"]) & mine == {guessed, empty}
    assert await _listed(db_session, ["us_eastern"]) & mine == {placed}
    assert await _listed(db_session, [], open_now=True) & mine == {placed}  # only when the rep turns Working hours now on
    assert await _listed(db_session) & mine == mine  # otherwise nobody is left out
    token = token_for(await make_user(db_session, role="sdr"), "sdr")
    summary = (await api.get(f"/api/v2/prospects/summary?account_id={account}", headers=bearer(token))).json()
    assert summary["timezone_unknown"] == 2
    counts = {row["region"]: row["count"] for row in (await api.get(f"/api/v2/prospects/zone-counts?account_id={account}", headers=bearer(token))).json()}
    assert counts["unknown"] == 2 and counts["us_eastern"] == 1


async def test_the_repair_dry_run_writes_nothing_and_counts_campaign_people_first(db_session):
    from tests.gtm.test_gtm_outreach import rep_actor

    rep = await rep_actor(db_session)
    account = await make_account(db_session, name="Repairco", headquarters="London, United Kingdom")
    from tests.gtm.test_gtm_linkedin_send import _campaign_step

    in_campaign = (await _campaign_step(db_session, rep, "Cam")).contact_id
    await db_session.execute(ProspectRecord.__table__.update().where(ProspectRecord.id == in_campaign).values(timezone=None, phone=None, enrichment_data={"prospecting": {"location": "Denver, CO"}}))
    phoned = await make_prospect(db_session, account, phone=NEW_YORK_PHONE, timezone="America/New_York", timezone_source="fallback")
    guessed = await make_prospect(db_session, account, phone=GUESS_PHONE, timezone="America/New_York")
    hopeless = await make_prospect(db_session, None, phone=None, timezone=None)
    verified = await make_prospect(db_session, account, phone=GUESS_PHONE, timezone="America/New_York", timezone_source="verified")
    await db_session.commit()

    tallies, lines = await repair_timezones.run(db_session, apply=False)
    await db_session.rollback()
    assert tallies["campaign"].fixed >= 1 and tallies["phone"].fixed >= 1
    assert any("In an active campaign" in line for line in lines) and "nothing changed" in lines[0]
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, phoned)).timezone_source == "fallback"  # dry run: untouched

    await repair_timezones.run(db_session, apply=True)
    db_session.expire_all()
    cam = await db_session.get(ProspectRecord, in_campaign)
    assert (cam.timezone, cam.timezone_source) == ("America/Denver", "inferred")
    assert ((await db_session.get(ProspectRecord, phoned)).timezone_source) == "inferred"
    guess = await db_session.get(ProspectRecord, guessed)
    assert (guess.timezone, guess.timezone_source) == ("Europe/London", "inferred")  # the company's HQ beats a default
    assert (await db_session.get(ProspectRecord, hopeless)).timezone is None
    assert (await db_session.get(ProspectRecord, verified)).timezone_source == "verified"


async def test_an_unknown_zone_never_drops_someone_from_my_days_callables(db_session):
    from gtm.modules.myday import sources

    account = await make_account(db_session, name="Callco")
    guessed = await make_prospect(db_session, account, timezone="America/New_York", phone=GUESS_PHONE, first_name="Una")
    rows = (await db_session.execute(select(sources.contacts).where(sources.contacts.c.id == guessed))).all()
    found = await sources.callables(db_session, rows)
    assert found[guessed].phone == GUESS_PHONE and found[guessed].timezone_source == "fallback"
