"""The Approver column shows the approval chain Approval settings stores for the channel's content kinds: every step, in order, with who holds each role."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.content import chains
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.sourcing.settings import load
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def _channel(page, name="Blog articles"):
    return next(c for c in page["channels"] if c["name"] == name)


async def _set(session, *, chain=None, holders=None):
    settings = await load(session)
    stored = dict(settings.event_sweeps or {})
    if chain is not None:
        stored[chains.CHAINS_KEY] = chain
    if holders is not None:
        stored[chains.HOLDERS_KEY] = holders
    settings.event_sweeps = stored
    flag_modified(settings, "event_sweeps")
    await session.commit()


def _piece(kind):
    return ContentPieceRecord(kind=kind, title=f"A {kind}", channel="Blog articles", program="be-found")


async def test_a_post_chain_shows_both_steps_in_order_and_a_channel_with_no_chain_shows_none(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", name="Raghav")
    await _plan(db_session, harika)
    assert _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["approval_chains"] == []  # no kind yet
    db_session.add(_piece("post"))
    await _set(db_session, chain={"post": [{"label": "Review", "approver_id": str(harika)}, {"label": "Approve", "approver_id": str(raghav)}]})
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    [chain] = _channel(page)["approval_chains"]
    assert chain["kind"] == "post" and [(s["label"], s["who"], s["nobody"]) for s in chain["steps"]] == [("Review", "Harika", False), ("Approve", "Raghav", False)]  # no step dropped
    overview = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    assert [s["who"] for s in _channel(overview)["approval_chains"][0]["steps"]] == ["Harika", "Raghav"]
    await _set(db_session, chain={})
    assert _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["approval_chains"] == []  # a kind with no chain gives none


async def test_a_role_step_shows_its_holder_or_nobody_and_the_author_step_reads_as_the_byline_person(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    priya, _ = await _person(db_session, "marketing", name="Priya Product")
    await _plan(db_session, harika)
    db_session.add_all([_piece("page"), _piece("founder_post")])
    await _set(db_session, chain={"page": [{"label": "Draft check", "approver_id": str(harika)}, {"label": "Product", "role": "product"}, {"label": "Client", "role": "client"}, {"label": "Owner", "role": "account_owner", "optional": True}],
                                  "founder_post": [{"label": "Harika", "approver_id": str(harika)}, {"label": "Author", "role": "author"}]},
               holders={"product": str(priya)})
    by_kind = {c["kind"]: c for c in _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["approval_chains"]}
    assert list(by_kind) == ["founder_post", "page"]  # two kinds with chains: two chains, sorted
    page = by_kind["page"]["steps"]
    assert [(s["who"], s["nobody"]) for s in page] == [("Harika", False), ("Priya Product", False), (None, True), (None, False)]
    assert page[1]["role_label"] == "the product reviewer" and page[2]["role_label"] == "the person who gets the client's sign-off" and page[3]["optional"] is True and page[3]["role_label"] == "the account owner"
    author = by_kind["founder_post"]["steps"][1]
    assert author["role_label"] == "the piece's author: the byline person" and author["who"] is None and author["nobody"] is False and author["stage"] == 1
    await db_session_inactive(db_session, priya)
    again = {c["kind"]: c for c in _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["approval_chains"]}
    assert again["page"]["steps"][1]["nobody"] is True  # a holder who has left is nobody, as in Needs a person


async def db_session_inactive(session, user_id):
    await session.execute(text("UPDATE users SET is_active = false WHERE id = :i"), {"i": user_id})
    await session.commit()


async def test_a_sequence_written_as_a_be_found_program_still_gives_its_plan_channel_the_chain(api, db_session):
    """Production's one sequence says program 'A Be found' and channel 'Pillar pages (5)'; the motion's program value is 'be-found'."""
    from datetime import date

    from gtm.modules.content_sequences.models import ContentSequenceRecord
    from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
    from sqlalchemy import select

    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", name="Raghav")
    await _plan(db_session, harika)
    motion = await db_session.scalar(select(MotionRecord).where(MotionRecord.key == "be-found"))
    db_session.add_all([ChannelRecord(motion_id=motion.id, name="Pillar pages (5)", state="on_track"),
                        ContentSequenceRecord(name="Pillar run", channel="pillar pages (5)", program="A Be found", piece_kind="page", status="awaiting_approval", interval_days=14, start_date=date(2026, 11, 20))])
    await _set(db_session, chain={"page": [{"label": "Review", "approver_id": str(harika)}, {"label": "Approve", "approver_id": str(raghav)}]})
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    [chain] = _channel(page, "Pillar pages (5)")["approval_chains"]
    assert chain["kind"] == "page" and [s["who"] for s in chain["steps"]] == ["Harika", "Raghav"]
    assert _channel(page, "Blog articles")["approval_chains"] == []  # no sequence: still the single approver
