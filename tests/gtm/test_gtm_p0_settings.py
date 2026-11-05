"""P0 settings batch (Rakesh, 4 Nov): numbers in E.164, no CFO persona, and view as that only Rakesh can write through."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import classify_persona
from gtm.modules.prospects.phones import to_e164
from gtm.tools import normalise_phones
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


def test_a_number_takes_its_country_from_itself_else_where_they_are_and_is_never_guessed():
    assert to_e164("+91 98765 43210") == "+919876543210"
    assert to_e164("0091 98765 43210") == "+919876543210"
    assert to_e164("(415) 555-2671", "Austin, TX") == "+14155552671"
    assert to_e164("098765 43210", None, "Bengaluru, India") == "+919876543210"
    assert to_e164("919876543210", "India") == "+919876543210"  # the country code typed without its +
    assert to_e164("(415) 555-2671") is None  # no country to read: left as typed
    assert to_e164("12345", "India") is None  # not a real number there
    assert to_e164("") is None and to_e164(None) is None


async def test_a_saved_number_goes_in_e164_and_the_tool_counts_then_rewrites_old_ones(db_session):
    account = await make_account(db_session, name="Appian", headquarters="Reston, VA")
    dana = await make_prospect(db_session, account, first_name="Dana", phone="(703) 555-0100")
    nowhere = await make_prospect(db_session, None, first_name="Lee", phone="555 0100")
    ravi = await make_prospect(db_session, account, first_name="Ravi", phone="+91 98765 43210", additional_phones=[{"number": "+91-80-4567-8901", "label": "office"}])
    await db_session.commit()

    tally = await normalise_phones.run(db_session, apply=False)
    assert (tally.counts["would_change"], tally.counts["cant_tell"]) == (3, 1)
    assert (await db_session.execute(text("select phone from contacts where id = :id"), {"id": dana})).scalar_one() == "(703) 555-0100"  # dry run: untouched

    await normalise_phones.run(db_session, apply=True)
    rows = {r.id: r for r in (await db_session.execute(text("select id, phone, additional_phones from contacts where id = any(:ids)"), {"ids": [dana, nowhere, ravi]}))}
    assert rows[dana].phone == "+17035550100" and rows[nowhere].phone == "555 0100"
    assert rows[ravi].phone == "+919876543210" and rows[ravi].additional_phones == [{"number": "+918045678901", "label": "office"}]

    # A number saved through either app's model goes in E.164 at once.
    record = await db_session.get(ProspectRecord, nowhere)
    record.phone, record.company_id = "(703) 555-0199", account
    await db_session.commit()
    assert (await db_session.execute(text("select phone from contacts where id = :id"), {"id": nowhere})).scalar_one() == "+17035550199"


def test_finance_is_not_a_persona_whatever_the_seniority():
    for title in ("CFO", "Chief Financial Officer", "VP Finance", "VP of Finance", "Director of Finance"):
        assert classify_persona(title, "c_suite") == "unknown", title
    assert classify_persona("CEO", "c_suite") == "economic_buyer"
    assert classify_persona("COO", None) == "economic_buyer"
    assert classify_persona("CTO", None) == "technical_evaluator"


async def test_only_rakesh_can_change_things_while_viewing_as_and_every_change_is_logged(api, db_session):
    rakesh = await make_user(db_session, role="admin", email="rakesh@beacon.test")
    other = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'view_as_write', true)"), {"u": rakesh})
    await db_session.commit()

    as_rep_by_rakesh = bearer(token_for(rep, "sdr", impersonated_by=rakesh))
    as_rep_by_other = bearer(token_for(rep, "sdr", impersonated_by=other))
    assert (await api.get("/api/v2/me", headers=as_rep_by_rakesh)).json()["view_only"] is False
    assert (await api.get("/api/v2/me", headers=as_rep_by_other)).json()["view_only"] is True
    assert (await api.get("/api/v2/me", headers=bearer(token_for(rep, "sdr")))).json()["view_only"] is False

    url = "/api/v2/me/preferences/calls.dock.position"
    assert (await api.put(url, json={"value": {"x": 300, "y": 40}}, headers=as_rep_by_rakesh)).status_code == 200
    assert (await api.get(url, headers=bearer(token_for(rep, "sdr")))).json()["value"] == {"x": 300, "y": 40}  # saved as the rep
    assert (await api.put(url, json={"value": {"x": 1, "y": 1}}, headers=as_rep_by_other)).status_code == 403
    assert (await api.put("/api/v2/me/preferences/BAD KEY", json={"value": 1}, headers=as_rep_by_rakesh)).status_code in (404, 422)

    logged = (await db_session.execute(text(
        "select actor_id, impersonated_by, detail from access_events where action = 'view_as_write' order by occurred_at"
    ))).all()  # fmt: skip
    assert [(r.actor_id, r.impersonated_by, r.detail["status"], r.detail["outcome"]) for r in logged] == [
        (rep, rakesh, 200, "done"), (rep, other, 403, "refused"), (rep, rakesh, logged[2].detail["status"], "failed"),
    ]
    # Reads while viewing as aren't logged as changes.
    assert all(r.detail["method"] == "PUT" for r in logged)
