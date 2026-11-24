"""The classic sequence runner holds a Not a fit account's emails too, rather than ending the sequence (fit_hold)."""
from __future__ import annotations

from datetime import datetime

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import fit_hold
from gtm.modules.sequences import sending
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_sequences import EMAIL, automatic_sequences, due_now, live, pinned_clock, runs_of  # noqa: F401


async def test_a_due_email_is_held_with_the_reason_and_goes_once_undone(api, db_session, pinned_clock):  # noqa: F811 - pinned_clock: a Tuesday afternoon, so the sending window and the day's end never depend on when the suite runs
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL])
    company = await make_account(db_session, name="Acme")
    prospect = await make_prospect(db_session, company, first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    account = await db_session.get(AccountRecord, company)
    await not_a_fit.mark(db_session, account, "Too small for us", rep_id, datetime.utcnow())
    await due_now(db_session)
    assert await sending.claim_due(db_session) == []
    run, = await runs_of(db_session, prospect)
    assert run.status == "attention" and run.attention == fit_hold.ACCOUNT_NOTE.format(account="Acme") and run.task_id is not None
    assert (await db_session.get(EnrollmentRecord, run.enrollment_id)).status == "active"
    await not_a_fit.undo(db_session, account, rep_id, datetime.utcnow())
    assert await fit_hold.release(db_session, datetime.utcnow()) == 1
    await db_session.flush()
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    assert job.to and job.subject == "Hi Ada"
