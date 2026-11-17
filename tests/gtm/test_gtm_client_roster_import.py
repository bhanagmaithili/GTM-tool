"""Client roster import (D37-2): matches accounts by domain then exact name, fills only empty permission fields, never creates an account, flags owners, refuses naming conflicts, dry run first."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.advocacy import roster_import as roster
from gtm.platform.errors import Conflict, Unprocessable
from gtm.tools import apply_client_roster as tool
from tests.gtm.factories import make_account, make_deal, make_user

KEEPER = "Harika"
HEAD = "Client,Permission status,Display name,Sign-off link,Signed-off date,Account owner,Notes,Agreed by\n"


async def _customer(session, name, domain=None, **columns):
    account = await make_account(session, name=name, domain=domain, **columns)
    await make_deal(session, account, stage="closed_won", name=f"{name} deal")
    return account


async def _no_rollback():
    return None


async def _setup(session):
    await make_user(session, role="marketing", name="Harika Rao", email="harika@beacon.li")
    return await make_user(session, role="ae", name="Sam Owner", email="sam@beacon.li")


def _csv(*lines):
    return (HEAD + "\n".join(lines) + "\n").encode()


async def test_dry_run_matches_by_domain_then_name_and_never_creates_an_account(db_session):
    await _setup(db_session)
    await _customer(db_session, "Keka HR", "keka.com")
    await _customer(db_session, "Encore Co", "encore.example")
    before = (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar()
    data = _csv("keka.com,named,,https://drive.example/k.pdf,2026-04-30,sam@beacon.li,,Jo Park", "Encore Co,unknown,,,,,,", "Ghost Ltd,named,,,,,,", "bad.example,maybe,,,,,,")
    got = await roster.check(db_session, data, KEEPER)
    by = {o.client: o for o in got.outcomes}
    assert (by["keka.com"].action, by["keka.com"].new_status) == ("create", "granted")
    assert (by["Encore Co"].action, by["Encore Co"].new_status) == ("create", "requested")
    assert by["Ghost Ltd"].action == "refuse" and "never created" in by["Ghost Ltd"].reason
    assert by["bad.example"].action == "refuse"
    assert got.keeper == "Harika Rao" and got.applied is False
    assert (await db_session.execute(text("SELECT count(*) FROM companies"))).scalar() == before
    assert (await db_session.execute(text("SELECT count(*) FROM client_permissions"))).scalar() == 0  # a dry run writes nothing


async def test_apply_needs_the_sha_and_fills_only_empty_fields(db_session):
    await _setup(db_session)
    account = await _customer(db_session, "Keka HR", "keka.com")
    await db_session.execute(text("INSERT INTO client_permissions (id, account_id, kind, status, evidence_url) VALUES (gen_random_uuid(), :a, 'logo', 'requested', 'https://mine.example/set-by-a-person')"), {"a": account})
    data = _csv("keka.com,named,,https://drive.example/new.pdf,2026-04-30,,Roster note,Jo Park")
    with pytest.raises(Conflict):
        await roster.apply(db_session, None, data, "wrong", KEEPER)
    checked = await roster.check(db_session, data, KEEPER)
    assert checked.outcomes[0].action == "fill" and checked.outcomes[0].kept == ["evidence_url"]
    done = await roster.apply(db_session, None, data, checked.file_sha, KEEPER)
    assert done.applied and done.outcomes[0].action == "fill"
    row = (await db_session.execute(text("SELECT evidence_url, granted_by_name, granted_on, notes, status FROM client_permissions WHERE account_id = :a"), {"a": account})).one()
    assert row.evidence_url == "https://mine.example/set-by-a-person"  # a person's value stays
    assert (row.granted_by_name, row.notes, row.status) == ("Jo Park", "Roster note", "requested")
    again = await roster.check(db_session, data, KEEPER)
    assert again.outcomes[0].action == "skip_exists"  # running it twice changes nothing more


async def test_owner_flags_no_owner_and_two_owners_are_reported_not_guessed(db_session):
    sam = await _setup(db_session)
    other = await make_user(db_session, role="ae", name="Second Owner", email="second@beacon.li")
    await _customer(db_session, "NoOwner Inc", "noowner.example")
    await _customer(db_session, "Solo Inc", "solo.example", assigned_to_id=sam)
    two = await _customer(db_session, "Duo Inc", "duo.example", assigned_to_id=sam)
    await make_deal(db_session, two, stage="closed_won", name="Duo second", assigned_to_id=other)
    got = await roster.check(db_session, _csv("noowner.example,unknown,,,,,,", "solo.example,unknown,,,,,,", "duo.example,unknown,,,,,,"), KEEPER)
    flags = {o.client: o.owner_flag for o in got.outcomes}
    assert flags["noowner.example"] == "no owner" and flags["solo.example"] == "" and flags["duo.example"].startswith("2 owners")


async def test_naming_conflict_with_approved_facts_refuses_the_row(db_session):
    await _setup(db_session)
    account = await _customer(db_session, "Keka HR", "keka.com")
    if not await roster._facts_have_naming(db_session):
        pytest.skip("Approved facts' naming columns land with marketing-facts-v5")
    await db_session.execute(text("INSERT INTO client_facts (id, account_id, kind, claim, status, named) VALUES (gen_random_uuid(), :a, 'number', 'Cut onboarding to 6 weeks', 'approved', false)"), {"a": account})
    got = await roster.check(db_session, _csv("keka.com,named,Keka,,,,,"), KEEPER)
    assert got.outcomes[0].action == "refuse" and "Naming conflict" in got.outcomes[0].reason


async def test_ambiguous_account_not_a_customer_and_missing_keeper_are_refused(db_session):
    await _setup(db_session)
    await _customer(db_session, "Twin A", "twin.example")
    await _customer(db_session, "Twin B", "twin-b.example", additional_domains='["twin.example"]')
    await make_account(db_session, name="Prospect Co", domain="prospect.example")
    got = await roster.check(db_session, _csv("twin.example,named,,,,,,", "prospect.example,named,,,,,,", "Prospect Co,named,,,,,,"), KEEPER)
    assert "accounts have the domain" in got.outcomes[0].reason and "Not a customer" in got.outcomes[1].reason
    await db_session.execute(text("UPDATE users SET is_active = false WHERE name = 'Harika Rao'"))
    with pytest.raises(Unprocessable):
        await roster.check(db_session, _csv("prospect.example,named,,,,,,"), KEEPER)


async def test_the_tool_is_dry_by_default_and_apply_needs_the_confirm_sha(db_session, tmp_path):
    await _setup(db_session)
    await make_user(db_session, role="admin", name="Rakesh", email="rakesh@beacon.li")
    await _customer(db_session, "Keka HR", "keka.com")
    sheet = tmp_path / "roster.csv"
    sheet.write_bytes(_csv("keka.com,unknown,,,,,,"))

    class Shared:
        """One session for the tool's every call. The tool rolls its session back after the dry run, which on the shared test session would also undo the test's own rows, so the rollback is a no-op here."""

        def __call__(self):
            return self

        async def __aenter__(self):
            session = db_session
            session.rollback = _no_rollback
            return session

        async def __aexit__(self, *_):
            return False

    out = tmp_path / "r.csv"
    await tool.run(sheet, "rakesh@beacon.li", KEEPER, out, False, None, None, factory=Shared())
    assert out.read_text().splitlines()[0].startswith("line,client") and (await db_session.execute(text("SELECT count(*) FROM client_permissions"))).scalar() == 0
    with pytest.raises(SystemExit):
        await tool.run(sheet, "rakesh@beacon.li", KEEPER, out, True, "nope", None, factory=Shared())
    await tool.run(sheet, "rakesh@beacon.li", KEEPER, out, True, roster.hashlib.sha256(sheet.read_bytes()).hexdigest(), tmp_path / "j.jsonl", factory=Shared())
    assert (await db_session.execute(text("SELECT count(*) FROM client_permissions"))).scalar() == 1
    assert (tmp_path / "j.jsonl").read_text().count("created") == 1
