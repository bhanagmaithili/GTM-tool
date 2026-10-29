"""Feature use: a page counts once a day per person, AI work counts from its own records, and only admins read it."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from gtm.modules.research.models import ResearchBrief
from tests.gtm.factories import bearer, make_user, token_for


async def test_pages_count_once_a_day_and_ai_from_its_own_records_by_role(api, db_session):
    admin = await make_user(db_session, role="admin")
    sdr, ae = await make_user(db_session, role="sdr"), await make_user(db_session, role="ae")
    for _ in range(3):
        assert (await api.post("/api/v2/adoption/opened", json={"feature": "my_day"}, headers=bearer(token_for(sdr, "sdr")))).status_code == 204
    await api.post("/api/v2/adoption/opened", json={"feature": "my_day"}, headers=bearer(token_for(ae, "ae")))
    await api.post("/api/v2/adoption/opened", json={"feature": "deal_page"}, headers=bearer(token_for(ae, "ae")))
    await db_session.execute(text("INSERT INTO feature_uses (day, user_id, feature) VALUES (:day, :user, 'my_day')"),
                             {"day": datetime.now(UTC).date() - timedelta(days=40), "user": sdr})  # outside four weeks
    db_session.add_all([ResearchBrief(kind="call", status="ready", requested_by_id=sdr), ResearchBrief(kind="meeting_notes", status="ready", requested_by_id=ae)])
    await db_session.flush()
    assert (await api.post("/api/v2/adoption/opened", json={"feature": "anything"}, headers=bearer(token_for(sdr, "sdr")))).status_code == 422

    assert (await api.get("/api/v2/adoption", headers=bearer(token_for(sdr, "sdr")))).status_code == 403
    report = (await api.get("/api/v2/adoption", headers=bearer(token_for(admin, "admin")))).json()
    features = {f["key"]: f for f in report["features"]}
    assert (features["my_day"]["people"], features["my_day"]["by_role"], features["my_day"]["days"]) == (2, {"sdr": 1, "ae": 1}, 2)
    assert features["deal_page"]["by_role"] == {"ae": 1} and features["call_prep"]["by_role"] == {"sdr": 1}
    assert features["prep_notes"]["people"] == 1 and features["sequences"]["people"] == 0  # nobody's are listed too, last
    assert report["features"][-1]["people"] == 0 and report["team"]["sdr"] >= 1


async def test_viewing_as_someone_isnt_counted_as_them(api, db_session):
    admin, sdr = await make_user(db_session, role="admin"), await make_user(db_session, role="sdr")
    viewing = token_for(sdr, "sdr", impersonated_by=admin)
    assert (await api.post("/api/v2/adoption/opened", json={"feature": "plan"}, headers=bearer(viewing))).status_code == 403
    assert not await db_session.scalar(text("SELECT count(*) FROM feature_uses WHERE user_id = :u"), {"u": sdr})
