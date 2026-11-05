"""P0 settings batch (Rakesh, 4 Nov): numbers in E.164, no CFO persona, and view as that only Rakesh can write through."""
from __future__ import annotations

import csv
import io

from sqlalchemy import text

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import classify_persona
from gtm.modules.prospects.phones import Decision, decide, normalised, to_e164
from gtm.tools import normalise_phones
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


def test_a_number_takes_a_typed_code_or_a_confirmed_country_and_anything_unclear_is_left_as_typed():
    """Rakesh, 5 Nov: "a lot of India numbers are also 10 digits … be careful in mapping these countries"."""
    assert decide("+91 98765 43210") == Decision("+919876543210", "IN", "typed +code", "would change")
    assert decide("0091 98765 43210").proposed == "+919876543210"
    assert decide("+19789061195").flag == "already E.164"
    assert decide("(415) 555-2671", "Austin, TX") == Decision("+14155552671", "US", "prospect country", "would change")
    assert decide("098765 43210", None, "Bengaluru, India") == Decision("+919876543210", "IN", "account HQ", "would change")
    assert decide("020 7946 0123", "London, United Kingdom").proposed == "+442079460123"
    # Vijitha (Sendbird, a US HQ): 978 is a US area code, but 97890… is also an Indian mobile. Left as typed.
    assert decide("9789061195", None, "San Mateo, CA") == Decision(None, "US", "account HQ", "ambiguous")
    # Marius (a Norwegian HQ): a leading 47 is never read as Norway's code.
    assert decide("4792494998", None, "Oslo, Norway").flag == "ambiguous"
    assert decide("919876543210", "India").flag == "ambiguous"  # nor a leading 91 as India's
    # Never a guess: no confirmed country, or not a real number there.
    assert decide("(415) 555-2671") == Decision(None, None, "", "no country")
    assert decide("12345", "India").flag == "invalid"
    assert to_e164("9789061195", None, "San Mateo, CA") is None and normalised("9789061195", None, "San Mateo, CA") == "9789061195"
    assert decide("").flag == "empty" and to_e164(None) is None


async def test_the_review_sheet_lists_every_number_and_apply_writes_only_the_certain_ones(db_session):
    account = await make_account(db_session, name="Sendbird", headquarters="San Mateo, CA")
    dana = await make_prospect(db_session, account, first_name="Dana", phone="(415) 555-0100")
    vijitha = await make_prospect(db_session, account, first_name="Vijitha", phone="9789061195")
    nowhere = await make_prospect(db_session, None, first_name="Lee", phone="555 0100")
    ravi = await make_prospect(db_session, account, first_name="Ravi", phone="+91 98765 43210", additional_phones=[{"number": "+91-80-4567-8901", "label": "office"}])
    await db_session.commit()

    review = await normalise_phones.run(db_session, apply=False)
    sheet = io.StringIO()
    normalise_phones.write_csv(review, sheet)
    rows = {(row["contact_id"], row["raw"]): row for row in csv.DictReader(io.StringIO(sheet.getvalue()))}
    assert list(next(csv.reader(io.StringIO(sheet.getvalue())))) == list(normalise_phones.COLUMNS)
    row = rows[(str(dana), "(415) 555-0100")]
    assert (row["proposed"], row["account_hq_country"], row["country_used"], row["how_decided"], row["flag"]) == ("+14155550100", "US", "US", "account HQ", "would change")
    assert (rows[(str(vijitha), "9789061195")]["flag"], rows[(str(vijitha), "9789061195")]["proposed"]) == ("ambiguous", "")
    assert rows[(str(nowhere), "555 0100")]["flag"] == "no country"
    assert rows[(str(ravi), "+91-80-4567-8901")]["proposed"] == "+918045678901"
    assert (await db_session.execute(text("select phone from contacts where id = :id"), {"id": dana})).scalar_one() == "(415) 555-0100"  # dry run: untouched

    await normalise_phones.run(db_session, apply=True)
    saved = {r.id: r for r in (await db_session.execute(text("select id, phone, additional_phones from contacts where id = any(:ids)"), {"ids": [dana, vijitha, nowhere, ravi]}))}
    assert (saved[dana].phone, saved[vijitha].phone, saved[nowhere].phone) == ("+14155550100", "9789061195", "555 0100")
    assert saved[ravi].phone == "+919876543210" and saved[ravi].additional_phones == [{"number": "+918045678901", "label": "office"}]

    # Saving through either app's model follows the same rule: a rep's edit never turns an Indian mobile into +1.
    record = await db_session.get(ProspectRecord, nowhere)
    record.phone, record.company_id = "9789061195", account
    await db_session.commit()
    assert (await db_session.execute(text("select phone from contacts where id = :id"), {"id": nowhere})).scalar_one() == "9789061195"
    record.phone = "(415) 555-0199"
    await db_session.commit()
    assert (await db_session.execute(text("select phone from contacts where id = :id"), {"id": nowhere})).scalar_one() == "+14155550199"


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
