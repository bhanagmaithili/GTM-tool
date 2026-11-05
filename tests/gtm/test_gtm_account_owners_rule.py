"""The account's owners are always the prospect's owners (Rakesh, 4 Nov): an account's AE or SDR change moves every prospect,
a prospect linked to an account takes its owners, a prospect's owners are changed on the account, and the repair tool lines
up what's there. An account with nobody in a slot leaves its prospects' owner as it is."""
from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.models.company import Company
from app.models.contact import Contact
from app.models.user import User
from app.services.contact_update import apply_contact_update
from app.services.sdr_reassignment import sync_company_ae_assignment_to_contacts, sync_company_sdr_assignment_to_contacts
from gtm.modules.accounts import handover
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.identity import UserRecord
from gtm.tools import sync_prospect_owners
from tests.gtm.factories import make_account, make_prospect, make_user

NOW = datetime(2026, 11, 4, 12)


async def _owners(session, *people) -> list[tuple]:
    session.expire_all()
    return [((p := await session.get(ProspectRecord, person)).assigned_to_id, p.sdr_id) for person in people]


async def test_a_new_account_owner_moves_every_prospect_including_a_different_active_one(db_session):
    old = await make_user(db_session, role="ae", name="Old Ae")
    other = await make_user(db_session, role="ae", name="Other Ae")
    new = await make_user(db_session, role="ae", name="New Ae")
    sdr = await make_user(db_session, role="sdr", name="Split Sdr")
    account = await make_account(db_session, assigned_to_id=old)
    followed = await make_prospect(db_session, account, assigned_to_id=old, sdr_id=sdr)
    split = await make_prospect(db_session, account, assigned_to_id=other)
    empty = await make_prospect(db_session, account)
    marketing = await make_prospect(db_session, account, assigned_to_id=other, lead_origin="marketing")
    await db_session.commit()

    done = await handover.hand_over(db_session, await db_session.get(AccountRecord, account), NOW, ae=await db_session.get(UserRecord, new))
    await db_session.commit()
    assert (done.ae_moved, done.overrode) == (3, 1)
    assert await _owners(db_session, followed, split, empty) == [(new, sdr), (new, None), (new, None)]
    # A shared account's marketing prospect follows its marketing owners, not the sales AE.
    assert (await _owners(db_session, marketing)) == [(other, None)]


async def test_the_classic_cascades_move_everyone_and_an_empty_account_slot_leaves_them(db_session):
    old = await make_user(db_session, role="ae", name="Old Ae")
    other = await make_user(db_session, role="ae", name="Other Ae")
    new = await make_user(db_session, role="ae", name="New Ae")
    keep_sdr = await make_user(db_session, role="sdr", name="Own Sdr")
    account = await make_account(db_session, assigned_to_id=old)
    split = await make_prospect(db_session, account, assigned_to_id=other, sdr_id=keep_sdr)
    await db_session.commit()

    company = await db_session.get(Company, account)
    company.assigned_to_id = new
    result = await sync_company_ae_assignment_to_contacts(db_session, company, old)
    # The account has no SDR: the prospect's own stays.
    await sync_company_sdr_assignment_to_contacts(db_session, company, None)
    await db_session.commit()
    assert result.kept_divergent == [] and len(result.moved) == 1
    assert await _owners(db_session, split) == [(new, keep_sdr)]


async def test_a_prospects_owner_is_changed_on_its_account_and_a_moved_prospect_takes_the_new_accounts(db_session):
    ae = await make_user(db_session, role="ae", name="Account Ae")
    other_ae = await make_user(db_session, role="ae", name="Other Ae")
    sdr = await make_user(db_session, role="sdr", name="Account Sdr")
    rep = await make_user(db_session, role="admin", name="Ada Admin")
    first = await make_account(db_session, name="First", assigned_to_id=ae, sdr_id=sdr)
    second = await make_account(db_session, name="Second", assigned_to_id=other_ae)
    person = await make_prospect(db_session, first, assigned_to_id=ae, sdr_id=sdr)
    await db_session.commit()
    actor = await db_session.get(User, rep)

    with pytest.raises(ValidationError, match="Owners come from the account"):
        await apply_contact_update(db_session, actor, await db_session.get(Contact, person), {"assigned_to_id": other_ae})
    await db_session.rollback()

    await apply_contact_update(db_session, await db_session.get(User, rep), await db_session.get(Contact, person), {"company_id": second})
    # The second account has no SDR, so theirs stays; its AE is theirs now.
    assert await _owners(db_session, person) == [(other_ae, sdr)]


async def test_the_repair_lists_then_lines_up_every_prospect(db_session):
    ae = await make_user(db_session, role="ae", name="Account Ae")
    other = await make_user(db_session, role="ae", name="Other Ae")
    gone = await make_user(db_session, role="ae", name="Gone Ae", is_active=False)
    left_acct = await make_user(db_session, role="ae", name="Left Account Ae", is_active=False)
    account = await make_account(db_session, name="Acme", assigned_to_id=ae)
    no_owner = await make_account(db_session, name="Nobody")
    departed = await make_account(db_session, name="Departed", assigned_to_id=left_acct)
    empty = await make_prospect(db_session, account)
    overridden = await make_prospect(db_session, account, assigned_to_id=other)
    replaced = await make_prospect(db_session, account, assigned_to_id=gone)
    alone = await make_prospect(db_session, no_owner, assigned_to_id=other)
    follows_departed = await make_prospect(db_session, departed, assigned_to_id=other)
    await db_session.commit()

    lines = await sync_prospect_owners.run(db_session, apply=False)
    await db_session.rollback()
    text = "\n".join(lines)
    assert "dry run, nothing changed" in lines[0]
    assert "AE: 1 empty, filled, 1 left the CRM, replaced, 2 a different active owner, overridden" in text
    assert "Left as they are, as their account has nobody in that slot: AE 1, SDR 0" in text
    assert "AE: Other Ae -> Account Ae: 1" in text and "Departed" in text
    assert await _owners(db_session, overridden) == [(other, None)]

    await sync_prospect_owners.run(db_session, apply=True)
    assert await _owners(db_session, empty, overridden, replaced, alone, follows_departed) == [(ae, None), (ae, None), (ae, None), (other, None), (left_acct, None)]
    assert (await db_session.scalars(select(ProspectRecord.id).where(ProspectRecord.assigned_to_id == other))).all() == [alone]


async def test_the_repair_leaves_agency_accounts_and_test_people_alone_by_default(db_session):
    ae = await make_user(db_session, role="ae", name="Account Ae")
    other = await make_user(db_session, role="ae", name="Other Ae")
    agency = await make_user(db_session, role="agency", name="Agency")
    account = await make_account(db_session, name="Acme", assigned_to_id=ae)
    real = await make_prospect(db_session, account, first_name="Kim", assigned_to_id=other)
    test_person = await make_prospect(db_session, account, first_name="TEST", last_name="Prospect", assigned_to_id=other)
    agency_account = await make_account(db_session, name="Agency Co", assigned_to_id=ae, sdr_id=agency)
    at_agency = await make_prospect(db_session, agency_account, first_name="Ann", assigned_to_id=other)
    await db_session.commit()

    lines = await sync_prospect_owners.run(db_session, apply=False)
    await db_session.rollback()
    assert "Left out of this run: 1 prospects at an account Agency owns, 1 prospects named TEST…" in "\n".join(lines)
    await sync_prospect_owners.run(db_session, apply=True)
    assert await _owners(db_session, real, test_person, at_agency) == [(ae, None), (other, None), (other, None)]
    included = await sync_prospect_owners.run(db_session, apply=False, skip_agency=False, skip_test=False)
    assert "Left out of this run" not in "\n".join(included)
