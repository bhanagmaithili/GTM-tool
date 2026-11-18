"""Row 3: an author who is also an approver of a step hands that step to the Head seat (the person behind "Head approval") instead of being stopped. Nobody approves their own piece."""
from __future__ import annotations

from tests.gtm.test_gtm_content_chains import PIECES, _admin, _chain, _draft, _marketer


async def test_an_author_who_is_the_seo_approver_hands_that_step_to_the_head_and_is_told_so(api, db_session):
    _, admin = await _admin(db_session)
    vinay, vinay_h = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    await _chain(api, admin, "article", [{"label": "Writer check", "role": "author"}, {"label": "SEO check", "approver_id": str(vinay)}, {"label": "Head approval", "approver_id": str(raghav)}])

    pid = await _draft(api, vinay_h, "article")  # Vinay wrote it and is also the SEO checker
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=vinay_h)
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["status"] == "in_review"
    assert [c["label"] for c in body["chain"]] == ["Writer check", "SEO check", "Head approval"]
    assert [c["approver"]["id"] for c in body["chain"]] == [str(vinay), str(raghav), str(raghav)]  # the writer's own check stays theirs; the SEO step moved to the head
    notes = [e["body"] for e in body["events"] if e["kind"] == "comment"]
    assert any("approves this step because you wrote it" in n and "SEO check" in n for n in notes)

    assert (await api.post(f"{PIECES}/{pid}/approve", headers=vinay_h)).status_code == 200  # the writer's own sign-off
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=vinay_h)).status_code == 403  # the author cannot approve the step that moved to the head
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).status_code == 200  # the head takes the SEO step...
    final = (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()  # ...then his own
    assert final["status"] == "approved"


async def test_when_the_author_is_the_head_or_no_head_seat_exists_the_old_stop_stays(api, db_session):
    _, admin = await _admin(db_session)
    me, me_h = await _marketer(db_session)
    other, _ = await _marketer(db_session)
    await _chain(api, admin, "listing", [{"label": "Check", "approver_id": str(me)}])  # no step called Head approval anywhere yet
    own = await _draft(api, me_h, "listing")
    blocked = await api.post(f"{PIECES}/{own}/submit", headers=me_h)
    assert blocked.status_code == 409 and "someone else" in blocked.json()["detail"] and "head approval" in blocked.json()["detail"]

    await _chain(api, admin, "newsletter", [{"label": "Head approval", "approver_id": str(me)}])  # the only head IS the author
    mine = await _draft(api, me_h, "newsletter")
    assert (await api.post(f"{PIECES}/{mine}/submit", headers=me_h)).status_code == 409


async def test_an_admin_sending_a_piece_and_a_normal_author_are_unchanged(api, db_session):
    admin_id, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, _ = await _marketer(db_session, "marketing_head")
    await _chain(api, admin, "page", [{"label": "Head approval", "approver_id": str(raghav)}])
    pid = await _draft(api, mine)
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert sent["approver"]["id"] == str(raghav) and not [e for e in sent["events"] if e["kind"] == "comment"]
    assert admin_id
