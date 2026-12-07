"""Lead scoring v0 (Raghav's scoring document): the profile and activity scores, decay, the caps and the bands. The five worked examples of the document are checked here (its company-complexity points are not stored anywhere yet, so a profile can read a few points lower than the document's figure, never higher)."""
from __future__ import annotations

from datetime import datetime, timedelta

from gtm.modules.lead_scoring import engine, rules

NOW = datetime(2026, 12, 2, 9, 0)
RULES = {**rules.DEFAULTS, "activity": {**rules.DEFAULTS["activity"], "ebook": 20, "webinar_attended": 20, "open": 5, "reply": 20, "visit": 2, "pricing": 10, "case_study": 5, "whitepaper": 20, "webinar_long": 25, "event_attended": 25}}


def sig(kind, days=1, ident=None):
    return engine.Signal(kind, NOW - timedelta(days=days), ident or f"{kind}-{days}")


def test_the_vp_is_hot_with_a_full_profile_and_strong_activity():
    person = engine.Person(title="VP Professional Services", employees=2000, revenue_usd=800e6, industry="Enterprise SaaS")
    got = engine.score(person, [sig("ebook"), sig("webinar_attended"), sig("open", ident="a"), sig("open", ident="b"), sig("reply")], NOW, RULES)
    assert got.profile == 100 and got.activity == 70 and got.band == engine.HOT  # email opens are not read by the first version, so these two opens are plain 5s


def test_a_director_is_ready_for_sdr_but_not_hot():
    person = engine.Person(title="Director of Customer Success", employees=300, revenue_usd=30e6, industry="Information Technology")
    got = engine.score(person, [sig("pricing"), sig("case_study"), sig("webinar_attended"), sig("whitepaper")], NOW, RULES)
    assert (got.profile, got.activity, got.combined, got.band) == (60, 55, 115, engine.READY)


def test_a_perfect_fit_with_little_activity_is_nurture():
    person = engine.Person(title="Head of Implementation", employees=5000, revenue_usd=1e9, industry="SaaS")
    got = engine.score(person, [sig("visit", ident="1"), sig("visit", ident="2"), sig("visit", ident="3")], NOW, RULES)
    assert got.profile == 99 and got.activity == 6 and got.band == engine.NURTURE


def test_a_small_company_with_lots_of_activity_stays_low_priority_even_over_a_combined_100():
    person = engine.Person(title="Program manager", employees=60, revenue_usd=1e6, industry="Information Technology")
    got = engine.score(person, [sig("webinar_long"), sig("event_attended"), sig("reply"), sig("pricing")], NOW, RULES)
    assert (got.profile, got.activity, got.combined, got.band) == (23, 80, 103, engine.LOW)


def test_a_student_who_asks_for_a_demo_is_disqualified_whatever_the_points():
    got = engine.score(engine.Person(title="MBA student", email="x@gmail.com"), [sig("demo_request")], NOW, RULES)
    assert got.band == engine.OUT and "Not a fit by job title" in (got.disqualified_for or "")


def test_points_fade_with_age_and_the_same_event_counts_once():
    ebook = lambda days: engine.activity([sig("ebook", days)], engine.Person(), NOW, RULES)[0]  # noqa: E731
    assert [ebook(d) for d in (5, 20, 45, 75, 95)] == [20, 15, 10, 5, 0]
    assert engine.activity([sig("ebook", 1, "same"), sig("ebook", 1, "same")], engine.Person(), NOW, RULES)[0] == 20


def test_positive_points_are_capped_and_deductions_do_not_fade_and_the_floor_holds():
    many = [sig("demo_request", ident=str(i)) for i in range(5)]
    assert engine.activity(many, engine.Person(), NOW, RULES)[0] == 100
    old_loss = engine.Signal("unsubscribe", NOW - timedelta(days=200), "u")
    assert engine.activity([old_loss], engine.Person(), NOW, RULES)[0] == -50
    assert engine.activity([old_loss, engine.Signal("unsubscribe", NOW, "v"), engine.Signal("unsubscribe", NOW, "w")], engine.Person(), NOW, RULES)[0] == -100


def test_a_personal_email_costs_ten_and_a_title_outside_the_icp_costs_nothing():
    act, why = engine.activity([sig("demo_request")], engine.Person(email="a@gmail.com"), NOW, RULES)
    assert act == 40 and [r.points for r in why] == [50, -10]
    assert engine.title_points("Marketing Manager", rules.DEFAULTS)[0] == 0


def test_seniority_alone_never_earns_title_points_and_missing_data_says_so():
    assert engine.title_points("CEO", rules.DEFAULTS)[0] == 0
    assert engine.score(engine.Person(), [], NOW, rules.DEFAULTS).profile is None
    assert engine.score(engine.Person(), [], NOW, rules.DEFAULTS).band == engine.LOW


def test_a_marked_not_a_fit_or_a_competitor_is_disqualified_and_saved_changes_must_be_of_the_right_kind():
    assert engine.score(engine.Person(title="VP Implementation", employees=2000, not_a_fit="Competitor"), [sig("demo_request")], NOW, rules.DEFAULTS).band == engine.OUT
    assert engine.score(engine.Person(competitor=True), [], NOW, rules.DEFAULTS).disqualified_for == "Competitor"
    assert rules.merged({"hot": {"profile": 80, "activity": 40}, "decay": "oops", "nope": 1})["hot"]["profile"] == 80
    assert rules.merged({"decay": "oops"})["decay"] == rules.DEFAULTS["decay"]


# ---- the stored score, the history and the API ----
import uuid  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import select  # noqa: E402

from gtm.modules.intake.models import InboundLeadRecord as Lead  # noqa: E402
from gtm.modules.intake.models import LeadActivityRecord as Event  # noqa: E402
from gtm.modules.lead_scoring import service  # noqa: E402
from gtm.modules.lead_scoring.models import LeadScoreHistoryRecord as History  # noqa: E402
from gtm.platform.errors import Conflict, Unprocessable  # noqa: E402
from tests.gtm.factories import make_account  # noqa: E402
from tests.gtm.test_gtm_marketing_control import _person, _plan  # noqa: E402

BASE = "/api/v2/lead-scoring"


async def _lead(session, *, title="VP Professional Services", lead_type="demo_request", status="pending", employees=2000, arr=800_000_000, email=None, is_test=False, company="Acme"):
    account_id = await make_account(session, name=company, domain=f"{company.lower()}.com", industry="Enterprise SaaS", employee_count=employees, arr_estimate=arr)
    lead = Lead(id=uuid.uuid4(), source="api", status=status, email=email or f"jo@{company.lower()}.com", first_name="Jo", last_name="Lee", company_name=company, domain=f"{company.lower()}.com", title=title, account_id=account_id, raw={"lead_type": lead_type}, received_at=datetime(2026, 12, 1, 9, 0), is_test=is_test)
    session.add(lead)
    await session.flush()
    return lead


async def test_a_demo_request_from_a_fit_person_is_scored_kept_and_history_is_written_once(db_session):
    lead = await _lead(db_session)
    row = await service.score_lead(db_session, lead, NOW)
    assert (row.profile, row.activity, row.band) == (100, 50, engine.HOT) and row.ready_at == NOW and row.reasons["profile"][0]["label"].startswith("Company size 2,000")
    await service.score_lead(db_session, lead, NOW)  # nothing changed: no second line
    assert len((await db_session.scalars(select(History).where(History.lead_id == lead.id))).all()) == 1
    later = await service.score_lead(db_session, lead, NOW + timedelta(days=40))  # the demo request has faded to 50%: 25 points
    assert later.activity == 25 and later.band == engine.NURTURE  # activity fell below 40: back to nurture
    assert later.ready_at == NOW  # the entry stays in history even if decay lowers the band later


async def test_a_lead_marked_not_a_fit_is_disqualified_with_the_reason_and_cannot_be_pushed(db_session):
    lead = await _lead(db_session, title="Marketing intern", status="not_a_fit", company="Gone")
    db_session.add(Event(id=uuid.uuid4(), lead_id=lead.id, kind="not_a_fit", summary="Company outside target market", at=datetime(2026, 12, 1, 10, 0)))
    await db_session.flush()
    row = await service.score_lead(db_session, lead, NOW)
    assert row.band == engine.OUT and row.reasons["disqualified_for"] == "Company outside target market"
    with pytest.raises(Conflict):
        await service.push_to_sales(db_session, lead.id, "They asked for a demo", uuid.uuid4(), NOW)


async def test_a_push_needs_a_reason_makes_ready_for_sdr_and_leaves_the_score_alone(db_session):
    lead = await _lead(db_session, title="Marketing Manager", lead_type="other", employees=40, arr=1_000_000, company="Smallco")
    actor = (await _person(db_session, "ceo"))[0]
    with pytest.raises(Unprocessable):
        await service.push_to_sales(db_session, lead.id, "  ", actor, NOW)
    before = await service.score_lead(db_session, lead, NOW)
    assert before.band == engine.LOW
    row = await service.push_to_sales(db_session, lead.id, "Met at a dinner, wants a demo", actor, NOW)
    assert service.shown_band(row) == engine.READY and row.band == engine.LOW and row.pushed_by_id == actor
    assert any(h.why.startswith("Pushed to sales") for h in (await db_session.scalars(select(History).where(History.lead_id == lead.id))).all())


async def test_the_api_recomputes_lists_by_band_explains_and_pushes_for_a_marketing_admin_only(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    hot = await _lead(db_session, company="Hotco")
    cold = await _lead(db_session, title="Marketing Manager", lead_type="other", employees=20, arr=None, company="Coldco")
    test = await _lead(db_session, company="Testco", is_test=True)
    hot.received_at = cold.received_at = test.received_at = datetime.utcnow() - timedelta(days=1)
    await db_session.commit()
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.post(f"{BASE}/recompute", headers=rep)).status_code == 403
    assert (await api.post(f"{BASE}/recompute", headers=h)).json() == {"scored": 2}  # the test lead is left out
    listed = (await api.get(f"{BASE}/people", headers=h)).json()
    assert [p["name"] for p in listed["items"]][0] == "Jo Lee" and listed["counts"]["hot"] == 1 and listed["counts"]["p2_low_priority"] == 1
    only = (await api.get(f"{BASE}/people", params={"band": "hot"}, headers=h)).json()["items"]
    assert [p["company"] for p in only] == ["Hotco"]
    why = (await api.get(f"{BASE}/leads/{hot.id}/why", headers=h)).json()
    assert why["person"]["band_label"] == "Hot" and why["profile"][0]["points"] == 25 and why["activity"][0]["points"] == 50 and why["history"]
    pushed = await api.post(f"{BASE}/leads/{cold.id}/push", json={"reason": "Asked for a demo at an event"}, headers=h)
    assert pushed.status_code == 200 and pushed.json()["band"] == "ready_for_sdr" and pushed.json()["pushed"] is True
    assert (await api.post(f"{BASE}/leads/{cold.id}/push", json={"reason": ""}, headers=h)).status_code == 422


async def test_the_nightly_pass_scores_recent_real_leads_only_and_decay_moves_a_band_without_anyone_pressing_anything(db_session):
    recent = await _lead(db_session, company="Newco")
    old = await _lead(db_session, company="Oldco")
    test = await _lead(db_session, company="Tstco", is_test=True)
    recent.received_at = test.received_at = datetime(2026, 12, 1, 9, 0)
    old.received_at = datetime(2026, 4, 1, 9, 0)  # more than 180 days before NOW
    await db_session.flush()
    assert await service.score_recent(db_session, NOW) == 1
    assert (await db_session.get(service.Score, recent.id)).band == engine.HOT and await db_session.get(service.Score, old.id) is None and await db_session.get(service.Score, test.id) is None
    assert await service.score_recent(db_session, NOW + timedelta(days=40)) == 1  # the demo request has faded to half: no longer Hot
    assert (await db_session.get(service.Score, recent.id)).band == engine.NURTURE


def test_the_nightly_job_is_scheduled_at_midnight_india_time():
    from app.celery_app import celery_app

    entry = celery_app.conf.beat_schedule["lead-scoring-nightly"]
    assert entry["task"] == "app.tasks.lead_scoring.nightly_score" and (entry["schedule"]._orig_hour, entry["schedule"]._orig_minute) == (18, 30)  # 18:30 UTC = 00:00 IST


async def _marked(session, company, *, agent=None, by_person=False):
    lead = await _lead(session, title="IT Manager", status="not_a_fit", company=company)
    session.add(Event(id=uuid.uuid4(), lead_id=lead.id, kind="not_a_fit", summary="Company outside target market", agent=agent, at=datetime(2026, 12, 1, 10, 0) if company == "Aco" else datetime(2026, 12, 1, 11, 0)))
    await session.flush()
    return lead


async def test_not_a_fit_to_review_lists_the_undecided_oldest_first_and_confirm_takes_one_off_the_list(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    second, first = await _marked(db_session, "Bco", agent="qualifier"), await _marked(db_session, "Aco")
    await db_session.commit()
    listed = (await api.get(f"{BASE}/not-a-fit", headers=h)).json()
    assert [r["company"] for r in listed] == ["Aco", "Bco"] and [r["marked_by"] for r in listed] == ["Rule", "AI"] and listed[0]["reason"] == "Company outside target market"
    assert (await api.post(f"{BASE}/leads/{first.id}/confirm-not-a-fit", headers=h)).json() == {"result": "confirmed"}
    assert [r["company"] for r in (await api.get(f"{BASE}/not-a-fit", headers=h)).json()] == ["Bco"]
    assert (await api.post(f"{BASE}/leads/{first.id}/confirm-not-a-fit", headers=h)).status_code == 409  # already confirmed
    assert (await db_session.get(Lead, first.id)).status == "not_a_fit"  # a confirmed one stays out of routing
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.get(f"{BASE}/not-a-fit", headers=rep)).status_code == 200  # anyone in the workspace reads the list
    assert (await api.post(f"{BASE}/leads/{second.id}/confirm-not-a-fit", headers=rep)).status_code == 403  # but only the people named for it decide


async def test_overturn_needs_a_reason_returns_the_lead_to_the_fit_path_and_keeps_the_reason_in_its_history(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    lead = await _marked(db_session, "Cco")
    await db_session.commit()
    assert (await api.post(f"{BASE}/leads/{lead.id}/overturn-not-a-fit", json={"reason": "  "}, headers=h)).status_code == 422
    done = await api.post(f"{BASE}/leads/{lead.id}/overturn-not-a-fit", json={"reason": "Real buyer, the title was misread"}, headers=h)
    assert done.status_code == 200 and (await db_session.get(Lead, lead.id)).status != "not_a_fit"
    assert [r for r in (await api.get(f"{BASE}/not-a-fit", headers=h)).json() if r["company"] == "Cco"] == []
    said = [e.summary for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id))).all()]
    assert any("Real buyer, the title was misread" in s for s in said)
    assert (await api.post(f"{BASE}/leads/{lead.id}/overturn-not-a-fit", json={"reason": "again"}, headers=h)).status_code == 422  # no longer Not a fit


# ---- the rules editor, and the email and website events that now score ----
def test_a_rule_that_cannot_be_used_is_refused_by_name_and_a_good_one_is_cleaned():
    import pytest as _pytest  # noqa: PLC0415

    got = rules.validate({"hot": {"profile": 80, "activity": 45}, "not_a_fit_words": ["Student ", "student", "  Intern"], "employees": [[50, 8], [1000, 25], [0, 0]]})
    assert got["hot"] == {"profile": 80, "activity": 45} and got["not_a_fit_words"] == ["student", "intern"] and got["employees"][0] == [1000, 25]
    for bad in ({"nope": 1}, {"hot": {"profile": 80}}, {"decay": [[7, 150]]}, {"activity": {"demo_request": 50}}, {"profile_max": 0}, {"employees": []}, {"title_tiers": {"p0": {"points": 5, "words": []}}}):
        with _pytest.raises(rules.RulesError):
            rules.validate(bad)


async def test_the_rules_are_read_saved_by_a_marketing_admin_scored_with_and_reset(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.get(f"{BASE}/rules", headers=rep)).json()["can_edit"] is False and (await api.put(f"{BASE}/rules", json={"rules": {}}, headers=rep)).status_code == 403
    first = (await api.get(f"{BASE}/rules", headers=h)).json()
    assert first["changed"] == [] and first["rules"]["hot"] == {"profile": 70, "activity": 40}
    bad = await api.put(f"{BASE}/rules", json={"rules": {"hot": {"profile": 999}}}, headers=h)
    assert bad.status_code == 422 and "Hot" in str(bad.json())
    saved = (await api.put(f"{BASE}/rules", json={"rules": {"hot": {"profile": 90, "activity": 60}}}, headers=h)).json()
    assert saved["changed"] == ["hot"] and saved["rules"]["hot"]["profile"] == 90 and saved["saved_by"] and saved["saved_at"]
    lead = await _lead(db_session, company="Ruleco")
    assert (await service.score_lead(db_session, lead, NOW)).band == engine.READY  # profile 100 and activity 50 no longer reach Hot (90 and 60)
    assert (await api.post(f"{BASE}/rules/reset", headers=h)).json()["changed"] == []


async def test_email_and_website_events_score_visits_count_once_a_day_and_a_privacy_proxy_open_never_scores(db_session):
    lead = await _lead(db_session, title="Marketing Manager", lead_type="other", employees=20, arr=None, company="Eventco")
    when = NOW - timedelta(days=1)
    for kind, detail in (("email_reply", {"ident": "m1"}), ("email_open", {"ident": "e1"}), ("email_open", {"ident": "e2", "proxy": True}), ("page_visit", {}), ("page_visit", {}), ("pricing_page", {})):
        db_session.add(Event(id=uuid.uuid4(), lead_id=lead.id, at=when, kind=kind, summary=kind, detail=detail))
    await db_session.flush()
    row = await service.score_lead(db_session, lead, NOW)
    points = {r["label"]: r["points"] for r in row.reasons["activity"]}
    assert sum(1 for label in points if label.startswith("Visited the website")) == 1 and sum(1 for label in points if label.startswith("Opened an email")) == 1
    assert row.activity == 25 + 5 + 2 + 10  # a reply, one open (the proxy open is not scored), one day of visits, the pricing page: each fully kept at one day old


# ---- who may do what ----
async def test_marketing_people_read_scoring_but_only_the_named_decide_and_only_admins_change_the_rules(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    avinash_id, avinash = await _person(db_session, "marketing", name="Avinash")
    vinay_id, vinay = await _person(db_session, "marketing", name="Vinay")
    abhinav_id, abhinav = await _person(db_session, "marketing", name="Abhinav")
    _, harika = await _person(db_session, "marketing", name="Harika")
    lead = await _lead(db_session, company="Roleco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    event = await _lead(db_session, company="Eventco", title="Marketing Manager", lead_type="event", employees=20, arr=None)
    flagged = await _lead(db_session, company="Flagco", status="not_a_fit")
    lead.received_at = event.received_at = flagged.received_at = datetime.utcnow() - timedelta(days=1)
    await db_session.commit()
    await api.post(f"{BASE}/recompute", headers=h)
    for who in (harika, avinash):  # everyone in the workspace reads
        assert (await api.get(f"{BASE}/people", headers=who)).status_code == 200 and (await api.get(f"{BASE}/rules", headers=who)).json()["can_edit"] is False
    assert (await api.get(f"{BASE}/me", headers=harika)).json() == {"rules": False, "not_a_fit": False, "push": False, "send": False, "budget_change": False}
    assert (await api.put(f"{BASE}/rules", json={"rules": {}}, headers=avinash)).status_code == 403 and (await api.post(f"{BASE}/recompute", headers=avinash)).status_code == 403
    assert (await api.post(f"{BASE}/leads/{lead.id}/push", json={"reason": "x"}, headers=avinash)).status_code == 403  # nobody is named yet: admins only, as before
    assert (await api.get(f"{BASE}/roles", headers=avinash)).status_code == 403
    roles = (await api.put(f"{BASE}/roles", json={"people": {"not_a_fit": [str(avinash_id)], "push": [str(avinash_id), str(vinay_id)], "push_events": [str(abhinav_id)]}}, headers=h)).json()
    assert roles["people"]["push"] == [str(avinash_id), str(vinay_id)] and roles["duties"]["push_events"] and any(u["name"] == "Vinay" for u in roles["users"])
    assert (await api.get(f"{BASE}/me", headers=avinash)).json() == {"rules": False, "not_a_fit": True, "push": True, "send": False, "budget_change": False}
    assert (await api.post(f"{BASE}/leads/{lead.id}/push", json={"reason": "Known buying signal"}, headers=vinay)).status_code == 200
    assert (await api.post(f"{BASE}/leads/{event.id}/push", json={"reason": "Met at the booth"}, headers=abhinav)).status_code == 200  # Abhinav pushes event contacts
    other = await _lead(db_session, company="Plainco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    await db_session.commit()
    assert (await api.post(f"{BASE}/leads/{other.id}/push", json={"reason": "x"}, headers=abhinav)).status_code == 403  # but not anyone else's
    assert (await api.post(f"{BASE}/leads/{flagged.id}/confirm-not-a-fit", headers=vinay)).status_code == 403  # Vinay is not named for Not a fit
    assert (await api.post(f"{BASE}/leads/{flagged.id}/confirm-not-a-fit", headers=avinash)).status_code == 200
    assert (await api.post(f"{BASE}/roles", json={}, headers=h)).status_code == 405 and (await api.put(f"{BASE}/roles", json={"people": {"nope": []}}, headers=h)).status_code == 422


async def test_a_push_takes_one_of_four_reasons_and_is_refused_for_do_not_contact_and_people_already_with_sales(db_session):
    actor, _ = await _person(db_session, "marketing", name="Pusher")
    first = await _lead(db_session, company="Reasonco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    row = await service.push_to_sales(db_session, first.id, "", actor, NOW, "engaging")  # a reason from the list needs no line
    assert row.push_reason == "Engaging with us"
    with pytest.raises(Unprocessable):
        await service.push_to_sales(db_session, (await _lead(db_session, company="Otherco", title="Marketing Manager", lead_type="other", employees=20, arr=None)).id, " ", actor, NOW, "other")  # Other needs the line
    with pytest.raises(Unprocessable):
        await service.push_to_sales(db_session, first.id, "x", actor, NOW, "nonsense")
    unsubscribed = await _lead(db_session, company="Stopco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    db_session.add(Event(id=uuid.uuid4(), lead_id=unsubscribed.id, kind="unsubscribe", summary="Unsubscribed", at=NOW))
    taken = await _lead(db_session, company="Takenco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    taken.assigned_to_id = actor
    await db_session.flush()
    with pytest.raises(Conflict, match="do-not-contact"):
        await service.push_to_sales(db_session, unsubscribed.id, "Known buyer", actor, NOW, "buying_signal")
    with pytest.raises(Conflict, match="with Sales"):
        await service.push_to_sales(db_session, taken.id, "Known buyer", actor, NOW, "buying_signal")


async def test_a_push_goes_to_the_sdr_routing_picks_who_is_told_and_can_send_it_back_and_the_marketer_is_told(api, db_session, monkeypatch):
    from app.models.notification import Notification
    from gtm.modules.intake import routing
    from gtm.modules.intake.schemas import RoutingPerson, RoutingSuggestion

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    sdr_id, sdr = await _person(db_session, "sdr", name="Priya")
    _, other_sdr = await _person(db_session, "sdr", name="Other")
    pusher_id, pusher = await _person(db_session, "marketing", name="Avinash")
    lead = await _lead(db_session, company="Pushco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    await db_session.commit()

    async def pick(session, lead_id, country=None):
        return RoutingSuggestion(assignee=RoutingPerson(id=sdr_id, name="Priya", role="sdr", is_admin=False, is_active=True), role="sdr", reason="rotation", territory=None, detail="Next in the rotation.")

    monkeypatch.setattr(routing, "suggest", pick)
    await api.put(f"{BASE}/roles", json={"people": {"push": [str(pusher_id)]}}, headers=h)
    done = await api.post(f"{BASE}/leads/{lead.id}/push", json={"kind": "priority_account", "reason": "On the target list"}, headers=pusher)
    assert done.status_code == 200 and done.json()["pushed"] is True
    told = (await db_session.scalars(select(Notification).where(Notification.user_id == sdr_id, Notification.type == "pushed_by_marketing"))).all()
    assert len(told) == 1 and "Priority account: On the target list" in told[0].title and told[0].workspace == "sales"
    await db_session.refresh(lead)
    assert lead.assigned_to_id == sdr_id
    state = (await api.get(f"{BASE}/leads/{lead.id}/push", headers=sdr)).json()
    assert state["pushed"] is True and state["can_send_back"] is True and state["by"] == "Avinash" and state["reason"].startswith("Priority account")
    assert (await api.get(f"{BASE}/leads/{lead.id}/push", headers=other_sdr)).json() == {"pushed": False, "reason": None, "by": None, "at": None, "can_send_back": False}  # nobody else sees it
    assert (await api.post(f"{BASE}/leads/{lead.id}/send-back", json={"reason": "Not the buyer"}, headers=other_sdr)).status_code == 403
    assert (await api.post(f"{BASE}/leads/{lead.id}/send-back", json={"reason": " "}, headers=sdr)).status_code == 422
    assert (await api.post(f"{BASE}/leads/{lead.id}/send-back", json={"reason": "Not the buyer; asked for a deck only."}, headers=sdr)).status_code == 200
    back = (await db_session.scalars(select(Notification).where(Notification.user_id == pusher_id, Notification.type == "push_sent_back"))).all()
    assert len(back) == 1 and "Priya" in back[0].title and "deck" in (back[0].body or "")
    await db_session.refresh(lead)
    assert lead.assigned_to_id is None and (await api.get(f"{BASE}/leads/{lead.id}/push", headers=pusher)).json()["pushed"] is False
    assert (await api.post(f"{BASE}/leads/{lead.id}/send-back", json={"reason": "again"}, headers=sdr)).status_code == 409  # nothing left to send back
    assert (await api.post(f"{BASE}/leads/{lead.id}/push", json={"kind": "engaging", "reason": ""}, headers=pusher)).status_code == 200  # it can be pushed again, with a new reason
