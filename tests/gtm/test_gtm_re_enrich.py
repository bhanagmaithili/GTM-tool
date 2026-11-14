"""A campaign's People tab: how many are missing a phone or a LinkedIn, the filter, and the admin's Re-enrich (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import uuid

import pytest

from gtm.modules.enrichment import providers
from gtm.modules.prospect_runs import re_enrich
from gtm.modules.sequences import views
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_outreach import email_step, enrolled, now, person, sequence_with
from tests.gtm.test_gtm_campaign_pause import rep_actor

pytestmark = pytest.mark.asyncio


async def _admin(session) -> Actor:
    user = await make_user(session, role="admin", name="Ann Admin", email=f"ann.{uuid.uuid4().hex[:5]}@beacon.li")
    return Actor(user_id=user, email="ann@beacon.li", name="Ann Admin", role="admin")


async def _campaign(session):
    rep = await rep_actor(session)
    company = await __import__("tests.gtm.test_gtm_outreach", fromlist=["company_for"]).company_for(session, rep)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2)])
    both = await person(session, rep, company, "Both", phone="+15550101")  # has both
    no_phone = await person(session, rep, company, "Nophone")  # no phone
    no_linkedin = await person(session, rep, company, "Nolink", phone="+15550102", linkedin_url="  ")  # blank (spaces) LinkedIn
    neither = await person(session, rep, company, "Neither", linkedin_url=None, title="VP of Implementation")
    for one in (both, no_phone, no_linkedin, neither):
        await enrolled(session, rep, sequence, one)
    return rep, sequence, {"both": both, "no_phone": no_phone, "no_linkedin": no_linkedin, "neither": neither}


async def test_counts_use_the_blank_rule_for_people_still_in_the_campaign_and_everyone_sees_them(db_session):
    rep, sequence, _ = await _campaign(db_session)
    found = await re_enrich.counts(db_session, rep, sequence)
    assert (found.people, found.phone, found.linkedin, found.can_re_enrich) == (4, 2, 2, False)
    assert (await re_enrich.counts(db_session, await _admin(db_session), sequence)).can_re_enrich is True


async def test_the_people_list_filters_to_those_missing_a_phone_or_linkedin(db_session):
    rep, sequence, ids = await _campaign(db_session)
    phone = await views.people(db_session, rep, sequence, None, None, None, "phone")
    assert sorted(item.prospect.id for item in phone.items) == sorted([ids["no_phone"], ids["neither"]])
    link = await views.people(db_session, rep, sequence, None, None, None, "linkedin")
    assert sorted(item.prospect.id for item in link.items) == sorted([ids["no_linkedin"], ids["neither"]])
    assert len((await views.people(db_session, rep, sequence, None, None, None, None)).items) == 4


async def test_the_confirm_step_counts_who_is_asked_for_what_and_asks_a_phone_below_director_too(db_session):
    rep, sequence, ids = await _campaign(db_session)
    admin = await _admin(db_session)
    shown = await re_enrich.plan(db_session, admin, sequence, ["phone", "linkedin"], now())
    assert (shown.people, shown.asked, shown.not_asked, shown.phones) == (3, 3, 0, 2)  # an admin's click asks a phone below Director too (R22, 14 Nov)
    assert shown.linkedins == 2 and shown.apollo_credits_worst_case == 10 and shown.batches == 1 and shown.note is None and shown.not_asked_why == {}
    only_phone = await re_enrich.plan(db_session, admin, sequence, ["phone"], now())
    assert only_phone.people == 2


async def test_only_an_admin_can_plan_or_start_it_and_it_needs_the_apollo_switch(db_session):
    rep, sequence, _ = await _campaign(db_session)
    with pytest.raises(Forbidden):
        await re_enrich.plan(db_session, rep, sequence, ["phone"], now())
    with pytest.raises(Forbidden):
        await re_enrich.start(db_session, rep, sequence, ["phone"], now(), _Background())
    admin = await _admin(db_session)
    with pytest.raises(Unprocessable, match="Apollo is switched off"):
        await re_enrich.start(db_session, admin, sequence, ["phone"], now(), _Background())


class _Background:
    def __init__(self):
        self.tasks = []

    def add_task(self, fn, *args):
        self.tasks.append((fn, args))


async def test_start_hands_the_asked_people_to_the_existing_enricher_in_the_background_and_status_reads_the_runs(db_session, monkeypatch):
    from gtm.modules.prospect_runs import queueing
    from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

    rep, sequence, ids = await _campaign(db_session)
    admin = await _admin(db_session)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, now(), apollo_fill_on=True)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    assert slot is not None

    async def usable(_session):
        return slot

    monkeypatch.setattr(queueing, "usable_slot", usable)
    background = _Background()
    started = await re_enrich.start(db_session, admin, sequence, ["phone", "linkedin"], now(), background)
    assert (started.asked, started.batches) == (3, 1) and len(background.tasks) == 1
    _, (entries, tag, by, worst) = background.tasks[0]
    assert sorted(entry.contact_id for entry in entries) == sorted(one for name, one in ids.items() if name != "both") and by == admin.email and worst == 10
    assert tag["sequence_id"] == str(sequence) and tag["job_phone_missing"] == 2 and tag["job_linkedin_missing"] == 2 and tag["no_holds"] is True

    # The enricher tags the runs it queues with this: status reads them, and found is what is no longer missing.
    from gtm.modules.prospect_runs import batches

    run = batches.queue(db_session, slot, [(uuid.uuid4(), batches.ENRICH)], now(), job="listed_enrich", extra=tag)
    run.status = "succeeded"
    await db_session.commit()
    assert isinstance(run, StudioRunRecord)
    from gtm.modules.prospects.models import ProspectRecord

    (await db_session.get(ProspectRecord, ids["no_linkedin"])).linkedin_url = "https://www.linkedin.com/in/found"
    await db_session.commit()
    state = await re_enrich.status(db_session, admin, sequence, now())
    assert (state.job_id, state.batches, state.batches_done, state.linkedin_found, state.linkedin_missing, state.phone_found) == (tag["job_id"], 1, 1, 1, 1, 0)


async def test_an_admin_viewing_as_a_rep_can_re_enrich_and_it_is_booked_to_the_admin(db_session, monkeypatch):
    """Rakesh, 14 Nov: only admins can view as someone, it changes no campaign, and the job is in the admin's name."""
    from sqlalchemy import text

    from gtm.modules.prospect_runs import queueing
    from gtm.modules.sourcing.models import StudioJobSlotRecord
    from gtm.platform.identity import UserRecord

    rep, sequence, _ = await _campaign(db_session)
    admin = await _admin(db_session)
    real = await db_session.get(UserRecord, admin.user_id)
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=admin.user_id)
    assert (await re_enrich.counts(db_session, viewing, sequence)).can_re_enrich and not (await re_enrich.counts(db_session, rep, sequence)).can_re_enrich
    assert (await re_enrich.plan(db_session, viewing, sequence, ["phone"], now())).people
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, now(), apollo_fill_on=True)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")

    async def usable(_session):
        return slot

    monkeypatch.setattr(queueing, "usable_slot", usable)
    background = _Background()
    await re_enrich.start(db_session, viewing, sequence, ["phone", "linkedin"], now(), background)
    _, (_entries, tag, by, _worst) = background.tasks[0]
    assert by == real.email and tag["job_by"] == real.name
    logged = (await db_session.execute(text("SELECT summary, impersonated_by FROM access_events WHERE action = 're_enrich'"))).one()
    assert logged[0] == f"Started a campaign re-enrich while viewing as {rep.name}" and logged[1] == admin.user_id
