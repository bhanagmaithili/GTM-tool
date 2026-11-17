"""B15-3: lead form leads pulled through a client, deduped on the response id, with campaign and form name. Written, not yet run."""
from sqlalchemy import select

from gtm.modules.intake import automation, linkedin_pull
from gtm.modules.intake.linkedin_pull import FakeClient, FormInfo, FormResponse
from gtm.modules.intake.models import InboundLeadRecord as Lead


def _client(broken=None):
    forms = [FormInfo(id="f1", name="Demo form", campaign="Q4 Demo"), FormInfo(id="f2", name="Guide form", campaign="Q4 Guide")]
    responses = {
        "f1": [FormResponse(id="r1", submitted_at="2026-11-16", answers={"Email": "a@acme-pull.test", "First name": "Ann", "Company": "Acme Pull", "Budget": "50k"})],
        "f2": [FormResponse(id="r2", submitted_at="2026-11-16", answers={"Email": "b@beta-pull.test", "First name": "Bo", "Company": "Beta Pull"})],
    }
    return FakeClient(forms, responses, broken)


async def test_off_pulls_nothing(db_session):
    result = await linkedin_pull.pull(db_session, _client())
    assert result.on is False and not result.forms
    assert (await db_session.scalars(select(Lead).where(Lead.channel.like("linkedin_ads:%")))).all() == []


async def test_on_adds_leads_with_form_and_campaign_and_a_second_pull_adds_nothing(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await db_session.commit()
    first = await linkedin_pull.pull(db_session, _client())
    assert first.added == 2
    leads = (await db_session.scalars(select(Lead).where(Lead.channel.like("linkedin_ads:%")))).all()
    by_form = {lead.form: lead for lead in leads}
    assert by_form["Demo form"].attribution["campaign"] == "Q4 Demo" and by_form["Demo form"].raw["form_answers"]["Budget"] == "50k"
    assert by_form["Guide form"].attribution["utm_source"] == "linkedin"
    again = await linkedin_pull.pull(db_session, _client())
    assert again.added == 0 and sum(one.duplicates for one in again.forms) == 2


async def test_one_broken_form_does_not_stop_the_others(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await db_session.commit()
    result = await linkedin_pull.pull(db_session, _client(broken={"f1"}))
    broken = next(one for one in result.forms if one.form == "Demo form")
    assert broken.error and result.added == 1
