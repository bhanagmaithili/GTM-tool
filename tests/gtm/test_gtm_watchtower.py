"""Watchtower and Signado: who gets saved to Sales Navigator, what comes back, and what it sets off."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text, update

from gtm.modules.intent import watchlist
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.people import key_people
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.watchtower import config, matching, queue, signado, signals, triage
from gtm.modules.watchtower.models import SalesNavPersonRecord, SalesNavQueueRecord, SalesNavRunRecord
from gtm.modules.watchtower.schemas import IncomingSignal, SalesNavPersonChange, SalesNavSettings, SignalsBody
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_prospect, make_user, token_for

NOW = datetime(2026, 10, 29, 12, 0)
JANE = "https://www.linkedin.com/in/Jane-Doe/"


async def account_with(session, domain: str, stage: str = "demo_done", *, owner=None, **deal_columns: Any):
    name = domain.split(".")[0].title()
    company = await make_account(session, name=name, domain=domain)
    deal = await make_deal(session, company, name=f"{name} - Beacon", stage=stage, stage_entered_at=NOW - timedelta(days=30), assigned_to_id=owner, **deal_columns)
    return company, deal


async def seen_on_salesnav(session, user) -> None:
    """Their Watchtower has reported a Sales Navigator page, so their sync can run (spec 48.7)."""
    await config.config_for(session, user, None, NOW, seen=True)


async def salesnav_rep(session):
    """An AE whose Watchtower has seen Sales Navigator."""
    user = await make_user(session, role="ae")
    await seen_on_salesnav(session, user)
    return user


async def on_the_list(session, user, change: SalesNavPersonChange | None = None) -> None:
    await seen_on_salesnav(session, user)
    await config.save_calibration(session, user, {"selectors": "ok"}, NOW)
    await config.save_person(session, user, change or SalesNavPersonChange(saves_enabled=True), NOW)


async def watch_of(session, domain: str) -> IntentWatchRecord:
    return await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == domain).execution_options(populate_existing=True))


def alert(**fields: Any) -> IncomingSignal:
    return IncomingSignal(**{"type": "post", "key": "a1", "person": "Jane Doe", "person_url": JANE, "company": "Acme", "detail": "Hello", "captured_at": "2026-10-28T10:00:00Z", **fields})


async def sent(session, user, *items: IncomingSignal, run_id: str = "run-1"):
    await seen_on_salesnav(session, user)
    return await signals.take_in(session, user, SignalsBody(run_id=run_id, signals=list(items)), "watchtower/0.2.0", NOW)


async def stored(session, **filters: Any) -> list[IntentSignalRecord]:
    return list((await session.scalars(select(IntentSignalRecord).filter_by(**filters).order_by(IntentSignalRecord.created_at).execution_options(populate_existing=True))).all())


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://www.linkedin.com/in/Jane-Doe/", "/in/jane-doe"),
        ("linkedin.com/in/jane-doe?utm=x", "/in/jane-doe"),
        ("https://uk.linkedin.com/in/jane-doe#top", "/in/jane-doe"),
        ("https://www.linkedin.com/sales/lead/ACwAAAB,NAME_SEARCH,x?y=1", "/sales/lead/ACwAAAB,NAME_SEARCH,x"),
        ("https://example.org/in/jane", None),
        (None, None),
    ],
)
def test_a_linkedin_address_comes_down_to_who_it_is(url, key):
    assert matching.person_key(url) == key


@pytest.mark.parametrize(
    ("signal_type", "text", "strength"),
    [
        ("job_change", "", "strong"), ("promotion", "", "strong"), ("left_company", "", "strong"), ("talent_move", "", "strong"),
        ("post", "Our go-live backlog is growing", "strong"), ("post", "Time to value matters", "strong"), ("post", "Happy Friday", "medium"),
        ("comment", "Onboarding is hard", "medium"), ("news", "", "medium"), ("profile_view", "implementation", "weak"), ("other", "", "medium"),
    ],
)  # fmt: skip
def test_how_strong_each_alert_is(signal_type, text, strength):
    assert signals.strength_of(signal_type, text) == strength


@pytest.mark.parametrize(
    ("engagement", "monitor", "text", "at_watched", "strength"),
    [
        ("comment", "Rocketlane", "Nice", True, "strong"), ("comment", "implementation backlog", "Nice", True, "strong"), ("post", "Some creator", "Our onboarding is slow", True, "strong"),
        ("reaction", "Rocketlane", "Nice", True, "medium"), ("comment", "Some creator", "Nice", True, "medium"), ("comment", "Rocketlane", "Nice", False, "medium"),
    ],
)  # fmt: skip
def test_how_strong_each_signado_lead_is(engagement, monitor, text, at_watched, strength):
    assert signado.strength_of(engagement, monitor, None, text, at_watched=at_watched) == strength


@pytest.mark.parametrize(("value", "engagement"), [("Commented", "comment"), ("reaction", "reaction"), ("LIKE", "reaction"), ("post", "post"), (None, "other")])
def test_signado_engagements_come_down_to_three(value, engagement):
    assert signado.engagement_of(value) == engagement


def test_signado_leads_arrive_in_any_envelope():
    assert signado.leads_of({"leads": [{"a": 1}, "junk"]}) == [{"a": 1}]
    assert signado.leads_of({"data": {"name": "Jane"}}) == [{"name": "Jane"}]
    assert signado.leads_of([{"a": 1}]) == [{"a": 1}]
    assert signado.leads_of({"name": "Jane"}) == [{"name": "Jane"}]
    assert signado.leads_of("nope") == []


async def test_key_people_put_engaged_and_senior_people_first_and_only_make_up_the_number_with_others(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    replied = await make_prospect(db_session, company, first_name="Ria", title="Analyst", linkedin_url="https://linkedin.com/in/ria")
    await add_activity(db_session, contact_id=replied, source="email_reply", type="email", content="Sounds good")
    vp = await make_prospect(db_session, company, first_name="Vic", title="VP Professional Services", linkedin_url="https://linkedin.com/in/vic")
    await make_prospect(db_session, company, first_name="Ann", title="Account Executive", linkedin_url="https://linkedin.com/in/ann")
    await make_prospect(db_session, company, first_name="Bob", title="Sales Rep", linkedin_url="https://linkedin.com/in/bob")
    await make_prospect(db_session, company, first_name="Nia", title="VP Delivery")
    names = [person.name.split()[0] for person in (await key_people(db_session, {company}))[company]]
    assert names[:2] == ["Ria", "Vic"] and len(names) == 3 and "Nia" not in names  # No LinkedIn, no place on the list.


async def test_the_nightly_fill_queues_each_aes_key_people_once_and_leaves_out_who_it_should(db_session):
    ae = await salesnav_rep(db_session)
    other = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    person = await make_prospect(db_session, company, first_name="Jane", last_name="Doe", title="VP Services", linkedin_url=JANE)
    won, _ = await account_with(db_session, "client.com", "closed_won", owner=other)
    await make_prospect(db_session, won, title="Head of Onboarding", linkedin_url="https://linkedin.com/sales/lead/ABC")
    cold, _ = await account_with(db_session, "cold.com", "cold", owner=ae)
    await make_prospect(db_session, cold, title="VP Services", linkedin_url="https://linkedin.com/in/cold")
    mql, _ = await account_with(db_session, "mql.com", "new_stage_18", owner=ae)
    await make_prospect(db_session, mql, title="VP Services", linkedin_url="https://linkedin.com/in/mql")
    nobody, _ = await account_with(db_session, "nobody.com")
    await make_prospect(db_session, nobody, title="VP Services", linkedin_url="https://linkedin.com/in/nobody")
    await watchlist.reconcile(db_session, NOW)

    result = await queue.fill(db_session, NOW)
    rows = (await db_session.scalars(select(SalesNavQueueRecord))).all()
    assert result.queued == 2 and len(rows) == 2
    mine = next(row for row in rows if row.ae_user_id == ae)
    assert (mine.contact_id, mine.segment, mine.name, mine.company, mine.status, mine.salesnav_url) == (person, "active", "Jane Doe", "Acme", "pending", None)
    theirs = next(row for row in rows if row.ae_user_id == other)
    assert theirs.segment == "client" and theirs.salesnav_url == theirs.linkedin_url

    assert (await queue.fill(db_session, NOW)).queued == 0  # Not twice.

    await db_session.execute(update(SalesNavQueueRecord).where(SalesNavQueueRecord.id == mine.id).values(status="saved"))
    assert (await queue.fill(db_session, NOW)).queued == 0  # Never re-queued once saved.


async def test_an_mql_joins_the_list_once_it_has_passed_the_check(db_session):
    ae = await salesnav_rep(db_session)
    company, deal = await account_with(db_session, "mql.com", "new_stage_18", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    assert (await queue.fill(db_session, NOW)).queued == 0
    from gtm.modules.deals.models import DealRecord

    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(mql_qualified_at=NOW, motion_fit="M1"))
    assert (await queue.fill(db_session, NOW)).queued == 1


async def test_failed_saves_retry_at_most_three_times_two_days_apart(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await queue.fill(db_session, NOW)
    row = await db_session.scalar(select(SalesNavQueueRecord))
    await queue.acknowledge(db_session, ae, row.id, "failed", "Button missing", NOW)
    assert (row.status, row.attempts, row.detail) == ("failed", 1, "Button missing")
    assert (await queue.fill(db_session, NOW + timedelta(days=1))).retried == 0  # Too soon.
    assert (await queue.fill(db_session, NOW + timedelta(days=2))).retried == 1
    assert row.status == "pending"
    await queue.acknowledge(db_session, ae, row.id, "no_save_button", None, NOW + timedelta(days=2))
    assert (await queue.fill(db_session, NOW + timedelta(days=4))).retried == 1
    await queue.acknowledge(db_session, ae, row.id, "failed", None, NOW + timedelta(days=4))
    assert row.attempts == 3
    assert (await queue.fill(db_session, NOW + timedelta(days=30))).retried == 0  # Three's the limit.
    assert row.status == "failed"


async def test_someone_who_stops_being_a_key_person_comes_off_the_list_unless_already_saved(db_session):
    ae = await salesnav_rep(db_session)
    company, deal = await account_with(db_session, "acme.com", owner=ae)
    first = await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    second = await make_prospect(db_session, company, title="VP Delivery", linkedin_url="https://linkedin.com/in/second")
    await watchlist.reconcile(db_session, NOW)
    await queue.fill(db_session, NOW)
    saved = await db_session.scalar(select(SalesNavQueueRecord).where(SalesNavQueueRecord.contact_id == first))
    await queue.acknowledge(db_session, ae, saved.id, "saved", None, NOW)
    from gtm.modules.deals.models import DealRecord

    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(stage="cold"))
    await watchlist.reconcile(db_session, NOW)
    result = await queue.fill(db_session, NOW)
    assert result.removed == 1
    assert await db_session.scalar(select(SalesNavQueueRecord).where(SalesNavQueueRecord.contact_id == second)) is None
    assert (await db_session.scalar(select(SalesNavQueueRecord).where(SalesNavQueueRecord.contact_id == first))).status == "saved"


async def test_the_kill_switch_and_a_person_being_off_stop_the_fill_and_the_queue(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await on_the_list(db_session, ae, SalesNavPersonChange(enabled=False))
    assert (await queue.fill(db_session, NOW)).queued == 0
    await on_the_list(db_session, ae, SalesNavPersonChange(enabled=True, saves_enabled=True))
    assert (await queue.fill(db_session, NOW)).queued == 1
    assert len(await queue.next_items(db_session, ae, None, NOW)) == 1

    await config.save_settings(db_session, ae, SalesNavSettings(enabled=False, save_cap=10, max_alert_pages=3, list_name="Beacon Watch", min_delay_s=20, max_delay_s=45), NOW)
    assert await queue.next_items(db_session, ae, None, NOW) == []
    assert (await config.config_for(db_session, ae, None, NOW)).enabled is False
    result = await sent(db_session, ae, alert())
    assert result.disabled and result.stored == 0
    assert await stored(db_session, source="salesnav") == []


async def test_an_admin_can_turn_saves_on_with_no_calibration_and_it_goes_in_the_access_log(db_session):
    ae = await salesnav_rep(db_session)
    admin = await make_user(db_session, role="admin", email="head@beacon.li")
    await config.save_person(db_session, ae, SalesNavPersonChange(saves_enabled=True), NOW, actor_id=admin)
    assert (await db_session.get(SalesNavPersonRecord, ae)).saves_enabled is True
    logged = (await db_session.execute(text("SELECT actor_id FROM access_events WHERE action = 'salesnav_saves_no_calibration'"))).scalar()
    assert logged == admin
    await config.save_person(db_session, ae, SalesNavPersonChange(saves_enabled=False), NOW)  # Turning them off is always fine.


async def test_config_starts_with_saves_off_and_the_specs_defaults(db_session):
    ae = await make_user(db_session, role="ae")
    found = await config.config_for(db_session, ae, "watchtower/0.2.0", NOW)
    # Sync waits for a Sales Navigator page (spec 48.7), then it's on with the spec's defaults.
    assert found.model_dump() == {"enabled": False, "saves_enabled": False, "save_cap": 50, "max_alert_pages": 3, "list_name": "Beacon Watch", "min_delay_s": 20, "max_delay_s": 45}
    assert (await db_session.get(SalesNavPersonRecord, ae)).last_client == "watchtower/0.2.0"
    assert (await config.config_for(db_session, ae, "watchtower/0.2.0", NOW, seen=True)).enabled is True


async def test_an_ae_can_have_their_own_cap_and_blank_goes_back_to_the_default(db_session):
    ae = await salesnav_rep(db_session)
    await config.save_person(db_session, ae, SalesNavPersonChange(save_cap=7), NOW)
    assert (await config.config_for(db_session, ae, None, NOW)).save_cap == 7
    # Changing something else leaves it alone.
    await config.save_person(db_session, ae, SalesNavPersonChange(enabled=True), NOW)
    assert (await config.config_for(db_session, ae, None, NOW)).save_cap == 7
    await config.save_person(db_session, ae, SalesNavPersonChange(save_cap=None), NOW)
    assert (await config.config_for(db_session, ae, None, NOW)).save_cap == 50


def test_the_cap_is_always_a_positive_number():
    person = lambda cap: SalesNavPersonRecord(save_cap=cap)  # noqa: E731
    assert config.cap_for({"save_cap": 30}, None) == 30
    assert config.cap_for({"save_cap": 30}, person(5)) == 5
    assert config.cap_for({"save_cap": 0}, None) == 50
    assert config.cap_for({"save_cap": "lots"}, person(-1)) == 50


async def test_the_queue_follows_the_aes_own_cap(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    for index in range(4):
        await make_prospect(db_session, company, title="VP Services", linkedin_url=f"https://linkedin.com/in/p{index}")
    await watchlist.reconcile(db_session, NOW)
    await queue.fill(db_session, NOW)
    await on_the_list(db_session, ae)
    await config.save_person(db_session, ae, SalesNavPersonChange(save_cap=2), NOW)
    assert len(await queue.next_items(db_session, ae, None, NOW)) == 2


async def test_the_queue_is_empty_until_saves_are_on_and_never_goes_over_the_cap(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    for index in range(4):
        await make_prospect(db_session, company, title="VP Services", linkedin_url=f"https://linkedin.com/in/p{index}")
    await watchlist.reconcile(db_session, NOW)
    await queue.fill(db_session, NOW)
    assert await queue.next_items(db_session, ae, None, NOW) == []  # Saves are off until the calibration's reviewed.

    await on_the_list(db_session, ae)
    await config.save_settings(db_session, ae, SalesNavSettings(enabled=True, save_cap=3, max_alert_pages=3, list_name="Beacon Watch", min_delay_s=20, max_delay_s=45), NOW)
    items = await queue.next_items(db_session, ae, None, NOW)
    assert len(items) == 3
    assert len(await queue.next_items(db_session, ae, 1, NOW)) == 1

    await queue.acknowledge(db_session, ae, items[0].queue_id, "saved", None, NOW)
    await queue.acknowledge(db_session, ae, items[1].queue_id, "already_saved", None, NOW)  # Nothing was touched, so it isn't counted.
    assert len(await queue.next_items(db_session, ae, None, NOW)) == 2
    await queue.acknowledge(db_session, ae, items[2].queue_id, "saved_no_list", None, NOW)
    assert len(await queue.next_items(db_session, ae, None, NOW)) == 1
    assert len(await queue.next_items(db_session, ae, None, NOW + timedelta(hours=25))) == 1  # The window has moved on.


async def test_nobody_acknowledges_anyone_elses_list(db_session):
    ae = await salesnav_rep(db_session)
    other = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await queue.fill(db_session, NOW)
    row = await db_session.scalar(select(SalesNavQueueRecord))
    from gtm.platform.errors import NotFound

    with pytest.raises(NotFound):
        await queue.acknowledge(db_session, other, row.id, "saved", None, NOW)
    assert row.status == "pending"


async def test_a_signal_matches_a_contact_by_their_address_and_is_kept_once_per_ae(db_session):
    ae = await salesnav_rep(db_session)
    other = await salesnav_rep(db_session)
    company, deal = await account_with(db_session, "acme.com", owner=ae)
    contact = await make_prospect(db_session, company, first_name="Jane", last_name="Doe", linkedin_url="linkedin.com/in/jane-doe")
    await watchlist.reconcile(db_session, NOW)

    result = await sent(db_session, ae, alert(salesnav_type="LEAD_SHARED_UPDATE", kind="alert", title="VP Services", headline="Jane Doe shared a post", post_url="https://linkedin.com/feed/1"))
    assert (result.received, result.stored, result.unmatched) == (1, 1, 0)
    row = (await stored(db_session, source="salesnav"))[0]
    assert (row.domain, row.deal_id, row.contact_id, row.company_id, row.ae_user_id, row.signal_key, row.triage) == ("acme.com", deal, contact, company, ae, "a1", None)
    assert (row.type, row.salesnav_type, row.kind, row.title, row.headline, row.person, row.date, row.source_url) == ("post", "LEAD_SHARED_UPDATE", "alert", "VP Services", "Jane Doe shared a post", "Jane Doe", "2026-10-28", "https://linkedin.com/feed/1")
    assert row.captured_at == datetime(2026, 10, 28, 10, 0)

    again = await sent(db_session, ae, alert(detail="Reworded"))
    assert (again.stored, again.duplicates) == (0, 1)
    # The other rep's Sales Navigator read the same alert: the account keeps it once (spec 48.6).
    assert (await sent(db_session, other, alert())).duplicates == 1
    assert len(await stored(db_session, source="salesnav")) == 1


async def test_a_long_sync_keeps_working_past_postgres_caching_its_plan(db_session):
    ae = await salesnav_rep(db_session)
    batch = [alert(key=f"k{index}", company="Nowhere") for index in range(12)]
    assert (await sent(db_session, ae, *batch)).stored == 12
    assert (await sent(db_session, ae, *batch)).duplicates == 12
    leads = [lead(id=f"l{index}", domain="newco.io", company="NewCo") for index in range(12)]
    assert (await signado.take_in(db_session, leads, NOW))["stored"] == 12
    assert (await signado.take_in(db_session, leads, NOW))["duplicates"] == 12


async def test_the_body_cant_say_who_the_signal_is_from(db_session):
    ae = await salesnav_rep(db_session)
    body = SignalsBody.model_validate({"run_id": "r", "signals": [{"key": "k", "type": "news", "company": "Nowhere", "ae_email": "someone@else.com", "ae_user_id": "x"}]})
    await signals.take_in(db_session, ae, body, None, NOW)
    assert (await stored(db_session, source="salesnav"))[0].ae_user_id == ae


async def test_unknown_people_at_watched_companies_are_kept_and_the_rest_wait_for_review(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await watchlist.reconcile(db_session, NOW)
    result = await sent(
        db_session, ae,
        alert(key="named", person_url="https://linkedin.com/in/stranger", company="Acme, Inc."),
        alert(key="page", person_url=None, person=None, kind="insight", type="account_growth", company=None, company_url="https://www.linkedin.com/company/acme/"),
        alert(key="lost", person_url="https://linkedin.com/in/nobody", company="Who Dis"),
    )  # fmt: skip
    assert (result.stored, result.unmatched) == (3, 1)
    rows = {row.signal_key: row for row in await stored(db_session, source="salesnav")}
    assert (rows["named"].domain, rows["named"].contact_id, rows["named"].company_id, rows["named"].triage) == ("acme.com", None, company, None)
    assert (rows["page"].domain, rows["page"].triage, rows["page"].person) == ("acme.com", None, None)  # An account insight names no person.
    assert (rows["lost"].domain, rows["lost"].triage) == (None, "unmatched")


async def test_a_strong_signal_makes_a_watched_account_due_and_a_weak_one_waits_for_its_check(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", "cold", owner=ae)
    await make_prospect(db_session, company, linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    assert (await watch_of(db_session, "acme.com")).trigger_reason is None
    result = await sent(db_session, ae, alert(type="profile_view"))
    assert result.triggered == 0 and (await watch_of(db_session, "acme.com")).trigger_reason is None

    result = await sent(db_session, ae, alert(key="a2", type="promotion"))
    watch = await watch_of(db_session, "acme.com")
    assert result.triggered == 1 and (watch.trigger_reason, watch.triggered_at) == ("salesnav", NOW)
    assert next(row for row in await stored(db_session, source="salesnav") if row.signal_key == "a2").is_trigger


async def test_at_a_client_only_a_contact_moving_on_sets_anything_off(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "client.com", "closed_won", owner=ae)
    await make_prospect(db_session, company, linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await sent(db_session, ae, alert(key="p", type="promotion"), alert(key="s", type="job_change", person_url="https://linkedin.com/in/stranger", company="Client"))
    assert (await watch_of(db_session, "client.com")).trigger_reason is None
    await sent(db_session, ae, alert(key="m", type="left_company"))
    assert (await watch_of(db_session, "client.com")).trigger_reason == "champion_moved"


async def test_nothing_is_kept_about_a_company_marked_do_not_target(db_session):
    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", "cold", owner=ae, do_not_target=True, do_not_target_reason="Asked us not to")
    await make_prospect(db_session, company, linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    result = await sent(db_session, ae, alert(type="job_change"))
    assert (result.stored, result.ignored) == (0, 1)
    assert await stored(db_session, source="salesnav") == []


async def test_each_sync_is_logged_and_parts_of_one_add_up(db_session):
    ae = await salesnav_rep(db_session)
    await sent(db_session, ae, alert(key="1", company="Nowhere"), alert(key="2", company="Nowhere"))
    await sent(db_session, ae, alert(key="2", company="Nowhere"), alert(key="3", company="Nowhere"))
    run = await db_session.scalar(select(SalesNavRunRecord).execution_options(populate_existing=True))
    assert (run.run_id, run.alerts_read, run.signals_stored, run.duplicates, run.unmatched, run.client) == ("run-1", 4, 3, 1, 3, "watchtower/0.2.0")
    assert (await db_session.get(SalesNavPersonRecord, ae)).last_sync_at == NOW


async def test_one_odd_signal_doesnt_cost_the_rest(db_session):
    ae = await salesnav_rep(db_session)
    body = SignalsBody.model_validate({"signals": [{"type": "brand_new_type", "company": "Nowhere", "detail": "No key at all", "captured_at": "not a date", "post_url": "javascript:alert(1)", "person_url": "not a url"}, {"key": "fine", "company": "Nowhere"}]})
    result = await signals.take_in(db_session, ae, body, None, NOW)
    assert result.stored == 2
    odd = next(row for row in await stored(db_session, source="salesnav") if row.signal_key != "fine")
    assert (odd.type, odd.source_url, odd.person_url, odd.captured_at) == ("other", None, None, NOW)
    assert odd.signal_key.startswith("derived:")
    assert (await signals.take_in(db_session, ae, body, None, NOW)).duplicates == 2  # The same alert, however it's identified.


async def test_strong_signals_reach_the_next_check_with_who_they_are_about(db_session):
    from gtm.modules.intent import payload
    from gtm.modules.sourcing.models import StudioRunRecord

    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, first_name="Jane", last_name="Doe", title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await sent(db_session, ae, alert(type="job_change", title="VP Services", post_url="https://linkedin.com/x", detail="Moved"), alert(key="lost", person_url="https://linkedin.com/in/n", company="Who Dis"))
    watch = await watch_of(db_session, "acme.com")
    run = StudioRunRecord(job_slot="intent.tracking", status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "event", "watch_ids": [str(watch.id)]})
    import json

    item = json.loads((await payload.build(db_session, run, NOW))["data"])["items"][0]
    assert item["watch_reason"] == "salesnav"
    assert item["external_signals"] == [{"source": "salesnav", "type": "job_change", "person": "Jane Doe", "title": "VP Services", "detail": "Moved", "date": "2026-10-28", "url": "https://linkedin.com/x"}]
    assert item["contacts"] == [{"name": "Jane Doe", "title": "VP Services", "linkedin_url": JANE}]


def lead(**fields: Any) -> dict[str, Any]:
    return {"id": "L1", "name": "Jane Doe", "linkedin_url": JANE, "title": "VP Services", "company": "Acme", "domain": "acme.com", "engagement_type": "comment", "source": "Rocketlane", "post_text": "Great post", "post_url": "https://linkedin.com/feed/9", "date": "2026-10-28", **fields}


async def test_the_webhook_refuses_everything_without_the_secret(monkeypatch):
    from gtm.platform.config import get_settings

    monkeypatch.setattr(get_settings(), "signado_webhook_secret", "")
    assert not signado.authorized("anything")
    monkeypatch.setattr(get_settings(), "signado_webhook_secret", "right")
    assert signado.authorized("right")
    assert not signado.authorized("wrong")
    assert not signado.authorized(None)


async def test_a_signado_lead_at_a_watched_company_is_stored_and_a_strong_one_triggers_a_check(db_session):
    ae = await salesnav_rep(db_session)
    company, deal = await account_with(db_session, "acme.com", "cold", owner=ae)
    contact = await make_prospect(db_session, company, linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    tally = await signado.take_in(db_session, {"leads": [lead()]}, NOW)
    assert tally == {"received": 1, "stored": 1, "duplicates": 0, "candidates": 0, "ignored": 0, "triggered": 1, "needs_mapping": 0}
    row = (await stored(db_session, source="signado"))[0]
    assert (row.domain, row.deal_id, row.contact_id, row.company_id, row.type, row.monitor, row.detail, row.source_url, row.date, row.strength, row.triage) == ("acme.com", deal, contact, company, "comment", "Rocketlane", "Great post", "https://linkedin.com/feed/9", "2026-10-28", "strong", None)
    assert (await watch_of(db_session, "acme.com")).trigger_reason == "signado"
    assert (await signado.take_in(db_session, [lead()], NOW))["duplicates"] == 1  # A retried webhook changes nothing.


async def test_a_reaction_is_medium_and_waits_for_the_next_check(db_session):
    ae = await salesnav_rep(db_session)
    await account_with(db_session, "acme.com", "cold", owner=ae)
    await watchlist.reconcile(db_session, NOW)
    tally = await signado.take_in(db_session, lead(engagement_type="reaction"), NOW)
    assert tally["stored"] == 1 and tally["triggered"] == 0
    assert (await stored(db_session, source="signado"))[0].strength == "medium"


async def test_signado_matches_by_domain_then_by_name(db_session):
    ae = await salesnav_rep(db_session)
    await account_with(db_session, "acme.com", "cold", owner=ae)
    await watchlist.reconcile(db_session, NOW)
    await signado.take_in(db_session, lead(id="by-name", domain=None, company="ACME Inc", linkedin_url="https://linkedin.com/in/x"), NOW)
    assert (await stored(db_session, source="signado"))[0].domain == "acme.com"


async def test_people_at_companies_we_dont_watch_become_candidates_and_never_research(db_session):
    from gtm.modules.sourcing.models import SourcingAccountRecord

    tally = await signado.take_in(db_session, lead(domain="newco.io", company="NewCo", linkedin_url="https://linkedin.com/in/new"), NOW)
    assert tally["candidates"] == 1 and tally["triggered"] == 0
    row = (await stored(db_session, source="signado"))[0]
    assert (row.triage, row.domain, row.person, row.strength) == ("candidate", "newco.io", "Jane Doe", "medium")
    assert await db_session.scalar(select(SourcingAccountRecord)) is None


async def test_a_signado_lead_about_a_do_not_target_company_is_dropped(db_session):
    await make_account(db_session, name="Acme", domain="acme.com", disposition="do_not_target")
    assert (await signado.take_in(db_session, lead(), NOW))["ignored"] == 1
    assert await stored(db_session, source="signado") == []


async def test_a_client_hears_nothing_from_signado(db_session):
    ae = await salesnav_rep(db_session)
    await account_with(db_session, "acme.com", "closed_won", owner=ae)
    await watchlist.reconcile(db_session, NOW)
    tally = await signado.take_in(db_session, lead(), NOW)
    assert tally["stored"] == 1 and tally["triggered"] == 0
    assert (await watch_of(db_session, "acme.com")).trigger_reason is None


async def test_the_lists_show_what_waits_and_dismissing_takes_it_off_for_good(db_session):
    ae = await salesnav_rep(db_session)
    await signado.take_in(db_session, lead(domain="newco.io", company="NewCo"), NOW)
    await sent(db_session, ae, alert(company="Who Dis", person_url="https://linkedin.com/in/n"))
    candidates = await triage.listed(db_session, "candidate", 50, 0, NOW)
    assert (candidates.total, candidates.candidates, candidates.unmatched) == (1, 1, 1)
    assert candidates.items[0].monitor == "Rocketlane"
    assert (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items[0].source == "salesnav"

    await triage.dismiss(db_session, candidates.items[0].id)
    assert (await triage.listed(db_session, "candidate", 50, 0, NOW)).total == 0
    await signado.take_in(db_session, lead(domain="newco.io", company="NewCo"), NOW)
    assert (await triage.listed(db_session, "candidate", 50, 0, NOW)).total == 0  # The same lead again stays dismissed.


async def test_unmatched_signals_go_after_30_days_and_candidates_stay(db_session):
    ae = await salesnav_rep(db_session)
    await sent(db_session, ae, alert(company="Who Dis", person_url="https://linkedin.com/in/n"))
    await signado.take_in(db_session, lead(domain="newco.io", company="NewCo"), NOW)
    assert await queue.purge_unmatched(db_session, NOW + timedelta(days=29)) == 0
    assert await queue.purge_unmatched(db_session, NOW + timedelta(days=31)) == 1
    remaining = await stored(db_session)
    assert [row.triage for row in remaining] == ["candidate"]


async def test_the_nightly_job_runs_once_at_the_planned_time(db_session):
    from datetime import timezone
    from zoneinfo import ZoneInfo

    ae = await salesnav_rep(db_session)
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await sourcing_settings.load(db_session)
    at_four = datetime(2026, 10, 29, 4, 5, tzinfo=ZoneInfo("America/Los_Angeles")).astimezone(timezone.utc).replace(tzinfo=None)
    assert await queue.nightly_if_due(db_session, at_four - timedelta(hours=1)) is None
    assert (await queue.nightly_if_due(db_session, at_four)).queued == 1
    assert await queue.nightly_if_due(db_session, at_four + timedelta(minutes=1)) is None


async def test_settings_show_each_ae_with_their_log_and_only_managers_change_them(api, db_session):
    ae = await make_user(db_session, role="ae", name="Pravalika")
    admin = await make_user(db_session, role="admin")
    company, _ = await account_with(db_session, "acme.com", owner=ae)
    await make_prospect(db_session, company, title="VP Services", linkedin_url=JANE)
    await watchlist.reconcile(db_session, NOW)
    await seen_on_salesnav(db_session, ae)
    await queue.fill(db_session, NOW)
    await sent(db_session, ae, alert(key="1", company="Nowhere"), alert(key="2", company="Nowhere"))
    await config.save_calibration(db_session, ae, {"selectors": "ok"}, NOW)
    await db_session.commit()

    assert (await api.get("/api/v2/watchtower/settings", headers=bearer(token_for(ae, role="ae")))).status_code == 403
    headers = bearer(token_for(admin, role="admin"))
    view = (await api.get("/api/v2/watchtower/settings", headers=headers)).json()
    row = next(person for person in view["people"] if person["user"]["id"] == str(ae))
    assert (row["enabled"], row["saves_enabled"], row["alerts_read"], row["signals_stored"], row["pending"]) == (True, False, 2, 2, 1)
    assert row["calibration_at"] and row["salesnav_seen_at"] and view["settings"]["list_name"] == "Beacon Watch"

    calibration = await api.get(f"/api/v2/watchtower/people/{ae}/calibration", headers=headers)
    assert calibration.json()["payload"] == {"selectors": "ok"}
    uploaded = await api.post(f"/api/v2/watchtower/people/{ae}/calibration", json={"payload": {"selectors": "from a file"}}, headers=headers)
    assert uploaded.status_code == 200 and next(person for person in uploaded.json()["people"] if person["user"]["id"] == str(ae))["calibration_at"]
    assert (await api.get(f"/api/v2/watchtower/people/{ae}/calibration", headers=headers)).json()["payload"] == {"selectors": "from a file"}
    assert (await api.post(f"/api/v2/watchtower/people/{ae}/calibration", json={"payload": "not a file"}, headers=headers)).status_code == 422
    changed = await api.patch(f"/api/v2/watchtower/people/{ae}", json={"saves_enabled": True}, headers=headers)
    assert next(person for person in changed.json()["people"] if person["user"]["id"] == str(ae))["saves_enabled"] is True
    bad = dict(view["settings"], min_delay_s=60, max_delay_s=30)
    assert (await api.put("/api/v2/watchtower/settings", json=bad, headers=headers)).status_code == 422
    assert (await api.post("/api/v2/watchtower/fill", headers=headers)).status_code == 200


async def test_the_lists_are_for_sales_reviewers(api, db_session):
    ae = await salesnav_rep(db_session)
    reviewer = await salesnav_rep(db_session)
    db_session.add(UserPermissionRecord(user_id=reviewer, capability="review_sales_sourcing", allowed=True))
    await signado.take_in(db_session, lead(domain="newco.io", company="NewCo"), NOW)
    await db_session.commit()
    assert (await api.get("/api/v2/watchtower/triage", headers=bearer(token_for(ae, role="ae")))).status_code == 403
    headers = bearer(token_for(reviewer, role="ae"))
    page = (await api.get("/api/v2/watchtower/triage?which=candidate", headers=headers)).json()
    assert page["total"] == 1
    assert (await api.post(f"/api/v2/watchtower/triage/{page['items'][0]['id']}/dismiss", headers=headers)).status_code == 204
    assert (await api.post(f"/api/v2/watchtower/triage/{page['items'][0]['id']}/dismiss", headers=headers)).status_code == 404
