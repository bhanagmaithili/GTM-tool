"""The Control panel's experiments (CP1e): written down, changed, decided only with a result, with a trail; marketing admins only."""
from __future__ import annotations

from datetime import date, timedelta


from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from tests.gtm.test_gtm_marketing_control import _person

# A start date always in the future, so a new experiment is "planned" whatever day the test runs (it was a fixed 17 Nov 2026).
STARTS, ENDS = (date.today() + timedelta(days=30)).isoformat(), (date.today() + timedelta(days=44)).isoformat()

BASE = "/api/v2/marketing/control"


async def _plan(session, lead):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", lead_user_ids=[str(lead)], sort_order=1, program_value="be-found")
    other = MotionRecord(key="be-there", letter="B", name="Be there", lead_user_ids=[], sort_order=2, program_value="be-there")
    session.add_all([motion, other])
    await session.flush()
    channel = ChannelRecord(motion_id=motion.id, name="Blog articles", state="on_track")
    foreign = ChannelRecord(motion_id=other.id, name="Booth", state="on_track")
    session.add_all([channel, foreign])
    await session.commit()
    return channel.id, foreign.id


async def test_an_experiment_is_written_down_changed_and_decided_only_with_a_result(api, db_session):
    _, ceo = await _person(db_session, "ceo", name="Rakesh")
    owner, _ = await _person(db_session, "marketing", name="Harika")
    channel, foreign = await _plan(db_session, owner)
    made = await api.post(f"{BASE}/motions/be-found/experiments", json={
        "hypothesis": "Shorter titles lift clicks", "change": "Cut titles to 6 words", "channel_id": str(channel), "starts_on": STARTS, "ends_on": ENDS,
        "metric": "Blog CTR", "owner_user_id": str(owner)}, headers=ceo)
    assert made.status_code == 201
    exp = made.json()
    assert (exp["channel"], exp["owner"]["name"], exp["status"], exp["decision"]) == ("Blog articles", "Harika", "planned", None)
    url = f"{BASE}/experiments/{exp['id']}"
    assert (await api.patch(url, json={"decision": "adopt"}, headers=ceo)).status_code == 422  # no result yet
    assert (await api.patch(url, json={"ends_on": "2026-11-01"}, headers=ceo)).status_code == 422  # ends before it starts
    assert (await api.patch(url, json={"channel_id": str(foreign)}, headers=ceo)).status_code == 422  # another motion's channel
    decided = (await api.patch(url, json={"result": "CTR 2.1% to 2.9%", "decision": "adopt"}, headers=ceo)).json()
    assert (decided["status"], decided["decision"], decided["result"]) == ("decided", "adopt", "CTR 2.1% to 2.9%")
    listed = (await api.get(f"{BASE}/motions/be-found/experiments", headers=ceo)).json()
    assert [e["id"] for e in listed] == [exp["id"]]
    trail = (await api.get(f"{BASE}/trail", params={"record_id": exp["id"]}, headers=ceo)).json()
    assert {(t["action"], t["field"]) for t in trail} >= {("create", "name"), ("decide", "result"), ("decide", "decision")}
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert [e["kind"] for e in log] == ["experiment", "experiment"] and "Adopted" in log[0]["text"]
    assert (await api.post(f"{BASE}/motions/nope/experiments", json={"hypothesis": "x"}, headers=ceo)).status_code == 404
    assert (await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": " "}, headers=ceo)).status_code == 422


async def test_open_experiments_list_before_decided_ones(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    owner, _ = await _person(db_session, "marketing")
    await _plan(db_session, owner)
    first = (await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "A", "starts_on": "2026-10-01"}, headers=ceo)).json()
    second = (await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "B", "starts_on": "2026-09-01", "ends_on": "2026-09-10"}, headers=ceo)).json()
    await api.patch(f"{BASE}/experiments/{first['id']}", json={"result": "ok", "decision": "drop"}, headers=ceo)
    listed = (await api.get(f"{BASE}/motions/be-found/experiments", headers=ceo)).json()
    assert [(e["hypothesis"], e["status"]) for e in listed] == [("B", "ended"), ("A", "decided")]
    assert second["status"] == "ended"


async def test_only_marketing_admins_reach_experiments(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    owner, plain = await _person(db_session, "marketing")
    _, head = await _person(db_session, "marketing_head")
    _, granted = await _person(db_session, "marketing_head", grant=True)
    await _plan(db_session, owner)
    made = await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "A"}, headers=ceo)
    for who in (plain, head):
        assert (await api.get(f"{BASE}/motions/be-found/experiments", headers=who)).status_code == 403
        assert (await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "B"}, headers=who)).status_code == 403
        assert (await api.patch(f"{BASE}/experiments/{made.json()['id']}", json={"metric": "x"}, headers=who)).status_code == 403
    assert (await api.get(f"{BASE}/motions/be-found/experiments", headers=granted)).status_code == 200
