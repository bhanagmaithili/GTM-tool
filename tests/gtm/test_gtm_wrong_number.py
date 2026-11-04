"""A wrong number is about the phone, not the person (Rakesh, 4 Nov): it marks that phone invalid and asks for a new number,
and never makes anyone DND or do not contact, whatever the screen or a workspace setting sends."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text

from app.models.contact import Contact
from app.models.user import User
from app.services.contact_update import apply_contact_update
from gtm.modules.prospects import reach
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.vocabulary import NEW_NUMBER_ACTION, WRONG_NUMBER
from gtm.platform import picklists
from gtm.platform.picklists import PicklistRow
from gtm.tools import restore_wrong_number_dnd as restore
from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for

OLD_FLAGS = {"status_dnd": True, "no_contact": True}  # the built-in setting until 2 Nov


async def _open_tasks(session, person) -> list[str]:
    rows = await session.execute(text("SELECT recommended_action FROM tasks WHERE entity_id = :id AND status = 'open'"), {"id": person})
    return [row[0] for row in rows]


async def test_a_wrong_number_call_leaves_dnd_and_do_not_contact_alone_and_asks_for_a_new_number(db_session, api):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Dialco")
    person = await make_prospect(db_session, account, phone="+44 20 7946 0018", email="una@dialco.example", sdr_id=rep, account_status="in_progress")
    await db_session.commit()

    # What the call screen sent while the setting said DND: the server keeps the status and the person as they were.
    contact = await db_session.get(Contact, person)
    await apply_contact_update(db_session, await db_session.get(User, rep), contact, {
        "call_status": "attempted", "call_disposition": WRONG_NUMBER, "call_notes": None, "call_last_at": datetime(2026, 11, 4, 10), "account_status": "dnd",
    })  # fmt: skip
    db_session.expire_all()
    saved = await db_session.get(ProspectRecord, person)
    assert (saved.account_status, saved.do_not_contact, saved.phone_status) == ("in_progress", False, "invalid")
    ways = reach.reach_of(saved)
    assert ways.email.live and ways.linkedin.live
    assert await _open_tasks(db_session, person) == [NEW_NUMBER_ACTION]

    # A new number closes the ask.
    version = saved.version
    fixed = await api.patch(f"/api/v2/prospects/{person}", json={"version": version, "phone": "+44 20 7946 0099"}, headers=bearer(token_for(rep, "sdr")))
    assert fixed.status_code == 200, fixed.text
    assert await _open_tasks(db_session, person) == []


async def test_no_setting_can_make_a_wrong_number_set_a_status(db_session, api):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    await db_session.commit()
    options = (await api.get("/api/v2/calls/options", headers=admin)).json()["dispositions"]
    picked = [{**option, "flags": {**option["flags"], "status_dnd": True}} if option["value"] == WRONG_NUMBER else option for option in options]
    refused = await api.put("/api/v2/settings/fields/prospect/call_disposition", json={"options": picked}, headers=admin)
    assert refused.status_code == 422 and "phone, not the person" in refused.text

    # A list saved before the rule still reaches the call screen without the status.
    stored = [option.model_dump() for option in picklists.defaults("prospect", "call_disposition")]
    for option in stored:
        if option["value"] == WRONG_NUMBER:
            option["flags"] = dict(OLD_FLAGS)
    store = picklists.store_for("prospect", "call_disposition")
    if store is None:
        db_session.add(PicklistRow(entity="prospect", field="call_disposition", options=stored, updated_at=datetime(2026, 10, 30)))
    else:
        await store.save(db_session, [picklists.PicklistOption.model_validate(option) for option in stored], [], None)
    await db_session.commit()
    served = {option["value"]: option["flags"] for option in (await api.get("/api/v2/calls/options", headers=admin)).json()["dispositions"]}
    assert served[WRONG_NUMBER] == {"no_contact": True} and served["do_not_contact_dnc"]["status_dnd"]


async def test_the_restore_lists_only_people_a_wrong_number_marked_and_writes_nothing_until_applied(db_session):
    rep = await make_user(db_session, role="sdr", name="Jacob Rep")
    account = await make_account(db_session, name="Restoreco")
    dnd_account = await make_account(db_session, name="Parked", account_status="dnd")
    migrated = await make_prospect(db_session, account, first_name="Mia", do_not_contact=True, do_not_contact_reason=restore.MIGRATION_REASON, account_status="dnd")
    status_only = await make_prospect(db_session, account, first_name="Sol", account_status="dnd")
    real_dnc = await make_prospect(db_session, account, first_name="Dan", do_not_contact=True, do_not_contact_reason=restore.MIGRATION_REASON, account_status="dnd")
    chosen = await make_prospect(db_session, account, first_name="Cy", account_status="dnd", account_status_reason="Asked us never to call")
    opted_out = await make_prospect(db_session, account, first_name="Ola", do_not_contact=True, do_not_contact_reason="Opted out by replying: stop", account_status="dnd")
    unsubscribed = await make_prospect(db_session, account, first_name="Uri", account_status="dnd", sequence_status="unsubscribed")
    parked = await make_prospect(db_session, dnd_account, first_name="Pia", account_status="dnd")
    no_call = await make_prospect(db_session, account, first_name="Nia", account_status="dnd", account_status_reason="Legal asked")
    everyone = (migrated, status_only, real_dnc, chosen, opted_out, unsubscribed, parked)
    for person in everyone:
        await add_activity(db_session, type="call", contact_id=person, created_by_id=rep, created_at=datetime(2026, 10, 28, 9), metadata={"call_disposition": WRONG_NUMBER})
    await add_activity(db_session, type="call", contact_id=real_dnc, created_by_id=rep, created_at=datetime(2026, 10, 29, 9), metadata={"call_disposition": "do_not_contact_dnc"})
    await db_session.commit()

    put_back, kept, lines = await restore.run(db_session, apply=False)
    await db_session.rollback()
    assert {finding.id for finding in put_back} == {migrated, status_only}
    assert {finding.id for finding in kept} == {real_dnc, chosen, opted_out, unsubscribed, parked}
    assert no_call not in {finding.id for finding in put_back + kept}
    assert "dry run, nothing changed" in lines[0] and any("Jacob Rep" in line and "28 Oct 2026" in line for line in lines)
    db_session.expire_all()
    assert (await db_session.get(ProspectRecord, migrated)).do_not_contact

    await restore.run(db_session, apply=True)
    db_session.expire_all()
    mia = await db_session.get(ProspectRecord, migrated)
    assert (mia.do_not_contact, mia.do_not_contact_reason, mia.account_status) == (False, None, None)
    assert (await db_session.get(ProspectRecord, status_only)).account_status is None
    assert (await db_session.get(ProspectRecord, real_dnc)).do_not_contact
    assert (await db_session.get(ProspectRecord, chosen)).account_status == "dnd"
    notes = await db_session.scalar(select(text("count(*)")).select_from(text("activities")).where(text("metadata->>'event' = 'wrong_number_dnd_restored'")))
    assert notes == 2
