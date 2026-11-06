"""F1-b: the writing rules as flags on deal-cycle drafts. Flags only, no word cap, never on a rep's own words, and never a reason a draft isn't kept."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.dealcycle import drafts, intake, views
from gtm.modules.outreach import writing_store
from gtm.modules.outreach.models import WritingCheckLogRecord
from tests.gtm.test_gtm_deal_cycle import NOW, scene

BAD = "Hi Dana,\n\nWe leverage your data — fast, simple and cheap.\n\nBest,\nSam"


async def flags_of(db_session, sdr) -> list[str]:
    card = next(item for item in (await views.page(db_session, sdr, rep_id=None, now=NOW)).cards if item.type == "email")
    return list(card.flags)


async def test_the_agents_words_on_a_deal_draft_get_writing_flags_and_they_are_logged(db_session):
    ae, sdr, _, deal = await scene(db_session)
    await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": BAD}, NOW)
    flags = await flags_of(db_session, sdr)
    assert any("Writing rule" in flag and "Buzzword" in flag for flag in flags) and any("dash" in flag for flag in flags) and any("three things" in flag for flag in flags)
    logged = (await db_session.scalars(select(WritingCheckLogRecord.message_type))).all()
    assert logged and set(logged) == {"deal_email"}


async def test_a_long_deal_email_isnt_flagged_for_length_and_a_plain_one_has_no_flags(db_session):
    ae, sdr, _, deal = await scene(db_session)
    long = "Hi Dana,\n\n" + " ".join(["We reviewed the plan and the owners agreed on dates."] * 40) + "\n\nBest,\nSam"
    await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": long}, NOW)
    assert not any("Writing rule" in flag for flag in await flags_of(db_session, sdr))


async def test_once_a_rep_changes_the_words_they_are_not_held_to_the_rules(db_session):
    ae, sdr, _, deal = await scene(db_session)
    row = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": BAD}, NOW)
    await drafts.edit(db_session, sdr, row.id, drafts.CycleDraftEdit(body="Hi Dana,\n\nWe leverage your data — and I mean it.\n\nBest,\nSam"), NOW)
    assert not any("Writing rule" in flag for flag in await flags_of(db_session, sdr))


async def test_an_error_in_the_writing_check_never_stops_a_draft_being_kept(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)

    async def boom(*_args):
        raise RuntimeError("rules broke")

    monkeypatch.setattr(writing_store, "load", boom)
    row = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": BAD}, NOW)
    assert row is not None and row.body
