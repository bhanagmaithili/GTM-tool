"""A prospect replied (Settings → Alerts): on from the start, told as the reply arrives, to the owner who didn't already get it."""
from __future__ import annotations

from gtm.modules.alerts import rules
from gtm.modules.alerts.engine import due_alerts
from gtm.modules.alerts.replies import reply_alerts, snippet
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def test_a_reply_tells_the_owner_unless_it_reached_their_own_mailbox(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    ae = await make_user(db_session, role="ae")
    manager = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Acme", assigned_to_id=ae)
    ada = await make_prospect(db_session, account, first_name="Ada", last_name="Lovelace", sdr_id=sdr, assigned_to_id=ae)
    text = "Thanks, Tuesday works.\n\nOn Mon, 26 Oct 2026, Jacob wrote:\n> Worth a quick call?"

    # In the SDR's own Gmail: they already have it, so nobody is told.
    assert await reply_alerts(db_session, contact_id=ada, received_by=sdr, key="m1", text=text) == []
    # Through Instantly (or into a teammate's mailbox): the SDR is told, once, with what they said.
    [alert] = await reply_alerts(db_session, contact_id=ada, received_by=None, key="instantly:e1", subject="Re: hi", text=text)
    assert (alert.user_id, alert.kind, alert.title, alert.body) == (sdr, "reply_received", "Ada Lovelace replied (Acme)", "Thanks, Tuesday works.")
    assert alert.dedup_key == "alert:reply:instantly:e1" and alert.payload["url"].endswith("?tab=activity")
    # Already told another way (the positive-reply suggestion): not again.
    assert await reply_alerts(db_session, contact_id=ada, received_by=None, key="e2", skip=(sdr,)) == []

    # No SDR: their AE. "Also tell" adds people; switching the rule off stops it.
    bo = await make_prospect(db_session, account, first_name="Bo", assigned_to_id=ae)
    admin = bearer(token_for(manager, "admin"))
    body = {"enabled": True, "settings": {"notify": [str(manager)]}}
    assert (await api.put("/api/v2/alerts/rules/reply_received", json=body, headers=admin)).status_code == 200
    told = await reply_alerts(db_session, contact_id=bo, received_by=None, key="e3", subject="Re: pricing")
    assert {a.user_id for a in told} == {ae, manager} and told[0].body == "Re: pricing"
    assert (await api.put("/api/v2/alerts/rules/reply_received", json={**body, "enabled": False}, headers=admin)).status_code == 200
    assert await reply_alerts(db_session, contact_id=bo, received_by=None, key="e4") == []


async def test_the_reply_rule_starts_on_and_isnt_part_of_the_hourly_run(api, db_session):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    listed = {r["key"]: r for r in (await api.get("/api/v2/alerts/rules", headers=admin)).json()["rules"]}
    assert listed["reply_received"]["enabled"] is True and listed["first_meeting_unmarked"]["enabled"] is False
    assert await rules.settings_if_on(db_session, "reply_received") == {"notify": []}
    assert "reply_received" not in {rule.key for rule, _ in await rules.switched_on(db_session)}
    assert await due_alerts(db_session) == []


def test_the_snippet_is_what_they_said_not_the_thread_below():
    assert snippet("Sounds good!\n> earlier email") == "Sounds good!"
    assert snippet("  Yes   please  \n\nOn Tue, Jacob <j@beacon.li> wrote:\nHi") == "Yes please"
    assert snippet("Yes please.\r\n\r\nOn Tue, Jacob <j@beacon.li> wrote:\r\n> Hi\r\n") == "Yes please."
    assert len(snippet("word " * 100)) == 200 and snippet("word " * 100).endswith("…")
    assert snippet(None) == ""
