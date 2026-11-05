"""MEDDPICC behind what its stage asks: My day's rows, the morning's one reminder per AE, and Beacon AI's read of the notes (owner's ask, 2026-11-02)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.vocabulary import GATED_FIELDS
from gtm.modules.meddpicc import digest, evidence, readiness
from gtm.platform import ai
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


def ago(**delta) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) - timedelta(**delta)


class FakeAi:
    """Claude's messages.create, saying what the notes back on the items asked for, and keeping what it was asked.
    ``left_out``: items the first answer leaves out (as a cut-off or careless answer would)."""

    def __init__(self, items: dict | None = None, *, every_item: bool = True, left_out: tuple[str, ...] = (), stop_reason: str = "tool_use",
                 then: list[tuple[tuple[str, ...], str]] | None = None):  # fmt: skip
        self.calls: list[dict] = []
        said = items or {"identify_pain": {"supports": 2, "why": "Dana said onboarding takes 90 days and costs them two hires.", "sources": ["Call, 2026-10-30"]}}
        # A real answer has every item (the schema requires it); the rest say nothing backs them.
        self.items = {**({field: {"supports": 0, "why": "Nothing shows it."} for field in GATED_FIELDS} if every_item else {}), **said}
        # Per call: what it leaves out and why it stops; ``then`` for the calls after the first, and all is said after that.
        self.script = [(left_out, stop_reason), *(then or [])]
        self.messages = self

    async def create(self, **request):
        self.calls.append(request)
        asked = request["tools"][0]["input_schema"]["properties"]["items"]["required"]
        skip, stop = self.script[len(self.calls) - 1] if len(self.calls) <= len(self.script) else ((), "tool_use")
        usage = SimpleNamespace(input_tokens=900, output_tokens=120, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        answer = {field: item for field, item in self.items.items() if field in asked and field not in skip}
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input={"items": answer})], usage=usage, stop_reason=stop)


async def _scene(session):
    ae, sdr = await make_user(session, role="ae", name="Ada"), await make_user(session, role="sdr", name="Sam")
    account = await make_account(session, name="Acme", domain="acme.example", assigned_to_id=ae)
    return ae, sdr, account


async def _mine(api, user, role="ae") -> list[dict]:
    response = await api.get("/api/v2/deal-cycle/mine", headers=bearer(token_for(user, role)))
    assert response.status_code == 200
    return response.json()["meddpicc"]


def _read(levels: dict[str, int]) -> dict:
    """The AE's levels and notes, read an hour later by Beacon AI and found to back them."""
    notes = {key: {"notes": f"What shows {key}", "updated_at": ago(hours=5).isoformat()} for key in levels}
    return {"meddpicc": levels, "meddpicc_details": notes, "meddpicc_evidence": {"read_at": ago(hours=1).isoformat(), "key": "k", "items": {key: {"supports": level, "why": "Shown on the call"} for key, level in levels.items()}}}


async def test_my_day_lists_the_aes_deals_behind_their_stage_furthest_first_and_leaves_the_sdr_out(api, db_session):
    ae, sdr, account = await _scene(db_session)
    demo = await make_deal(db_session, account, name="Demo", stage="demo_done", assigned_to_id=ae, sdr_id=sdr, stage_entered_at=ago(days=3))
    poc = await make_deal(db_session, account, name="Poc", stage="poc_wip", assigned_to_id=ae, stage_entered_at=ago(days=8))
    await make_deal(db_session, account, name="Caught up", stage="demo_done", assigned_to_id=ae, qualification=_read({"identify_pain": 1}))
    await make_deal(db_session, account, name="Too early", stage="demo_scheduled", assigned_to_id=ae)
    await make_deal(db_session, account, name="Won", stage="closed_won", assigned_to_id=ae)

    rows = await _mine(api, ae)
    assert [row["deal_id"] for row in rows] == [str(poc), str(demo)]
    assert rows[1]["happened"] == "Moved to DEMO DONE" and rows[1]["gaps"] == ["Identified Pain: Identified needed, you have Not started"]
    assert "Champion: Validated needed, you have Not started" in rows[0]["gaps"]
    assert await _mine(api, sdr, "sdr") == []


async def test_the_morning_reminder_lists_each_aes_pending_deals_once_a_day_and_opens_the_first(monkeypatch, db_session):
    monkeypatch.setattr(ai, "claude_client", lambda: None)  # the morning's reads have their own test
    ae, _, account = await _scene(db_session)
    other = await make_user(db_session, role="ae", name="Bea")
    poc = await make_deal(db_session, account, name="Poc", stage="poc_wip", assigned_to_id=ae)
    demo = await make_deal(db_session, account, name="Demo", stage="demo_done", assigned_to_id=ae)
    await make_deal(db_session, account, name="Theirs", stage="demo_done", assigned_to_id=other, qualification=_read({"identify_pain": 1}))
    morning = datetime(2026, 11, 4, 14, 30)  # 06:30 PT

    assert await digest.morning(db_session, datetime(2026, 11, 4, 13, 30), allowed=True) == {"reads": 0, "sent": 0}  # 05:30 PT: not yet
    assert (await digest.morning(db_session, morning, allowed=True))["sent"] == 1
    rows = (await db_session.execute(text("SELECT user_id, title, body, action_payload, dismissed_at FROM notifications WHERE type = 'meddpicc_pending' ORDER BY created_at"))).all()
    assert [(row.user_id, row.title) for row in rows] == [(ae, "MEDDPICC pending on 2 deals")]
    assert rows[0].body.startswith("- Poc (POC WIP): ") and "\n- Demo (DEMO DONE): Identified Pain: Identified needed, you have Not started" in rows[0].body
    assert rows[0].action_payload == {"deal_id": str(poc)}
    # Once a day: later the same morning nothing goes; the next morning it goes again, and yesterday's is put away.
    assert (await digest.morning(db_session, morning + timedelta(hours=2), allowed=True))["sent"] == 0
    deal = await db_session.get(DealRecord, demo)
    deal.qualification = _read({"identify_pain": 1})
    await db_session.commit()
    assert (await digest.morning(db_session, morning + timedelta(days=1), allowed=True))["sent"] == 1
    rows = (await db_session.execute(text("SELECT title, dismissed_at FROM notifications WHERE type = 'meddpicc_pending' ORDER BY created_at"))).all()
    assert [row.title for row in rows] == ["MEDDPICC pending on 2 deals", "MEDDPICC pending on 1 deal"] and rows[0].dismissed_at is not None and rows[1].dismissed_at is None


async def test_the_reminder_stays_quiet_where_the_schedule_isnt_allowed_or_the_rule_is_off(api, db_session):
    ae, _, account = await _scene(db_session)
    await make_deal(db_session, account, name="Demo", stage="demo_done", assigned_to_id=ae)
    morning = datetime(2026, 11, 4, 14, 30)
    assert (await digest.morning(db_session, morning, allowed=False))["sent"] == 0
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    assert (await api.put("/api/v2/alerts/rules/meddpicc_pending", json={"enabled": False, "settings": {}}, headers=bearer(admin))).status_code == 200
    assert (await digest.morning(db_session, morning, allowed=True))["sent"] == 0


async def test_beacon_ai_reads_the_notes_against_the_definitions_once_per_change_and_never_sets_a_level(monkeypatch, db_session):
    ae, _, account = await _scene(db_session)
    noted = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Dana: onboarding takes 90 days, two hires a year.", "updated_at": ago(hours=3).isoformat()}}}
    deal_id = await make_deal(db_session, account, name="Acme - Beacon", stage="qualified_lead", assigned_to_id=ae, qualification=noted)
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    deal = await db_session.get(DealRecord, deal_id)
    assert await evidence.read(db_session, deal, ago(hours=1), user_id=ae) is None
    await db_session.commit()
    [call] = fake.calls
    assert "Dana: onboarding takes 90 days" in call["messages"][0]["content"] and "No specific numbers provided." in call["system"]
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    assert deal.qualification["meddpicc"] == {"identify_pain": 1}  # the AE's level, untouched
    [pain, _] = readiness.check(deal.qualification, {"identify_pain": 2, "competition": 1})
    assert (pain.state, pain.supports, pain.why) == ("level", 2, "Dana said onboarding takes 90 days and costs them two hires.")
    cost = await db_session.scalar(text("SELECT count(*) FROM ai_calls WHERE feature = 'meddpicc.evidence'"))
    assert cost == 1

    # Nothing changed: nothing is paid for again.
    assert await evidence.read(db_session, deal, ago(), user_id=ae) is None and len(fake.calls) == 1
    # The AE writes more: it's unread until the next read, which looks again.
    deal.qualification = {**deal.qualification, "meddpicc_details": {"identify_pain": {"notes": "Dana and their CFO both said it costs two hires.", "updated_at": ago(minutes=1).isoformat()}}}
    await db_session.commit()
    assert readiness.stale(deal.qualification)
    assert await evidence.read(db_session, deal, ago(), user_id=ae) is None and len(fake.calls) == 2


async def test_with_no_ai_the_read_says_so_and_the_move_waits(monkeypatch, db_session):
    ae, _, account = await _scene(db_session)
    deal_id = await make_deal(db_session, account, stage="demo_done", assigned_to_id=ae, qualification={"meddpicc_details": {"identify_pain": {"notes": "They want faster go-lives."}}})
    monkeypatch.setattr(ai, "claude_client", lambda: None)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) == evidence.OFF


async def test_each_morning_reads_again_only_the_deals_whose_notes_changed(monkeypatch, db_session):
    ae, _, account = await _scene(db_session)
    note = {"meddpicc_details": {"champion": {"notes": "Dana set up the call with their VP.", "updated_at": ago(days=2).isoformat()}}}
    changed = await make_deal(db_session, account, name="Changed", stage="poc_wip", assigned_to_id=ae, qualification=note)
    fake = FakeAi({"champion": {"supports": 2, "why": "Dana set up a call with their VP for us.", "sources": ["Rep's note"]}})
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    gates = await readiness.load(db_session)
    assert await digest.refresh(db_session, gates, ago()) == 1 and len(fake.calls) == 1
    # Read and unchanged since: the next morning doesn't pay for it again.
    assert await digest.refresh(db_session, gates, ago()) == 0 and len(fake.calls) == 1
    deal = await db_session.get(DealRecord, changed, populate_existing=True)
    assert readiness.read_of(deal.qualification)[1]["champion"]["supports"] == 2


async def test_the_read_sees_what_the_crm_filled_in_so_an_item_it_filled_isnt_read_as_empty(monkeypatch, db_session):
    """P0, 4 Nov: Pain filled in by an accepted MEDDPICC task (a summary and evidence, no rep note) was read as backing nothing."""
    ae, _, account = await _scene(db_session)
    filled = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {
        "summary": "Onboarding takes 90 days and costs two hires a year.", "evidence": "\"we lose a quarter per customer\"",
        "contact": {"name": "Dana Lee", "title": "VP Services"}, "updated_at": ago(hours=3).isoformat(), "auto_applied": True,
    }}}  # fmt: skip
    deal_id = await make_deal(db_session, account, name="Filled", stage="demo_scheduled", assigned_to_id=ae, qualification=filled)
    fake = FakeAi({"identify_pain": {"supports": 1, "why": "Dana said onboarding takes 90 days.", "sources": ["Filled in by the CRM"]}})
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(hours=1), user_id=ae) is None
    await db_session.commit()
    [call] = fake.calls
    asked = call["messages"][0]["content"]
    assert "Filled in by the CRM" in asked and "Onboarding takes 90 days" in asked and "we lose a quarter" in asked and "Dana Lee, VP Services" in asked
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    [pain] = readiness.check(deal.qualification, {"identify_pain": 1})
    assert pain.ok  # Demo done's Pain at Identified: the AE's level and the read both reach it


async def test_the_morning_also_reads_demo_scheduled_deals_so_the_move_to_demo_done_is_current(monkeypatch, db_session):
    ae, _, account = await _scene(db_session)
    note = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Dana: go-lives take a quarter.", "updated_at": ago(days=1).isoformat()}}}
    deal_id = await make_deal(db_session, account, name="Booked", stage="demo_scheduled", assigned_to_id=ae, qualification=note)
    fake = FakeAi({"identify_pain": {"supports": 1, "why": "Dana said go-lives take a quarter.", "sources": ["Rep's note"]}})
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    gates = await readiness.load(db_session)
    assert await digest.refresh(db_session, gates, ago()) == 1
    assert (await digest.pending_by_owner(db_session, gates)) == {}  # read, but nobody's reminded about Demo scheduled deals
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    assert readiness.check(deal.qualification, {"identify_pain": 1})[0].ok



async def test_a_cut_off_or_incomplete_answer_is_never_kept_and_says_so(monkeypatch, db_session):
    """ABBYY, 4 Nov: an answer cut off before Pain was kept, and Pain read as "the notes back Not started" with no reason."""
    ae, _, account = await _scene(db_session)
    noted = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Loosing deals to competiors because of long imple cycles", "updated_at": ago(hours=4).isoformat()}}}
    deal_id = await make_deal(db_session, account, name="ABBYY", stage="demo_scheduled", assigned_to_id=ae, qualification=noted)
    never = (("identify_pain",), "tool_use")
    for fake in (FakeAi(left_out=("identify_pain",), then=[never] * 9), FakeAi({"metrics": {"supports": 1, "why": "Shown."}}, every_item=False)):
        monkeypatch.setattr(ai, "claude_client", lambda fake=fake: fake)
        deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
        assert await evidence.read(db_session, deal, ago(), user_id=ae) == evidence.UNFINISHED
        await db_session.commit()
        deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
        assert readiness.read_of(deal.qualification)[0] is None  # nothing kept
    # Each read stops at its four calls, every one logged as incomplete.
    assert await db_session.scalar(text("SELECT count(*) FROM ai_calls WHERE feature = 'meddpicc.evidence' AND outcome = 'incomplete'")) == 8
    # A complete answer is kept, with a reason on every item.
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi({"identify_pain": {"supports": 1, "why": "They lose deals to long implementations.", "sources": ["Rep's note"]}}))
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id, populate_existing=True), ago(), user_id=ae) is None
    await db_session.commit()
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    [pain] = readiness.check(deal.qualification, {"identify_pain": 1})
    assert pain.ok and pain.why == "They lose deals to long implementations."


async def test_an_item_a_saved_read_left_out_is_not_read_yet_and_is_read_again(monkeypatch, db_session):
    """A read saved before reads were checked, with nothing on Pain: "not read yet", never "Not started", and read again."""
    ae, _, account = await _scene(db_session)
    note = {"notes": "Loosing deals to competiors because of long imple cycles", "updated_at": ago(hours=4).isoformat()}
    old = {"read_at": ago(hours=3).isoformat(), "key": "old", "items": {"metrics": {"supports": 0, "why": "Nothing shows it."}}}
    deal_id = await make_deal(db_session, account, name="Cut off", stage="demo_scheduled", assigned_to_id=ae,
                              qualification={"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": note}, "meddpicc_evidence": old})  # fmt: skip
    deal = await db_session.get(DealRecord, deal_id)
    [pain] = readiness.check(deal.qualification, {"identify_pain": 1})
    assert (pain.state, pain.supports, pain.problem()) == ("unread", None, "Identified Pain: Identified needed, the notes haven't been read yet")
    assert readiness.stale(deal.qualification)
    fake = FakeAi({"identify_pain": {"supports": 1, "why": "They lose deals to long implementations."}})
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    old_key = evidence.key_of(await evidence.inputs(db_session, deal, ago()))
    deal.qualification = {**deal.qualification, "meddpicc_evidence": {**old, "key": old_key}}  # same words: read again all the same
    await db_session.commit()
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id, populate_existing=True), ago(), user_id=ae) is None and len(fake.calls) == 1


async def test_with_nothing_written_every_item_says_so(db_session):
    ae, _, account = await _scene(db_session)
    deal_id = await make_deal(db_session, account, name="Blank", stage="demo_scheduled", assigned_to_id=ae, qualification={})
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) is None
    await db_session.commit()
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    [pain] = readiness.check(deal.qualification, {"identify_pain": 1})
    assert (pain.state, pain.supports, pain.why) == ("level", 0, evidence.NOTHING)  # no level yet, and the read says why



async def test_what_the_crm_filled_in_from_an_email_not_clearly_the_accounts_is_never_read(db_session):
    from tests.gtm.factories import add_activity

    ae, _, account = await _scene(db_session)
    deal_id = await make_deal(db_session, account, name="Mapped or not", stage="demo_scheduled", assigned_to_id=ae, qualification={})
    unmapped = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal_id, email_from="ada@beacon.li", email_to="pat@investor.example")
    mapped = await add_activity(db_session, type="email", source="personal_email_sync", deal_id=deal_id, email_from="dana@acme.example", email_to="ada@beacon.li")
    call = await add_activity(db_session, type="call", source="aircall", deal_id=deal_id)
    details = {"identify_pain": {"summary": "Private: they lose a quarter per customer.", "evidence_activity_id": str(unmapped), "updated_at": ago(hours=2).isoformat()},
               "champion": {"summary": "Dana pushes it internally.", "evidence_activity_id": str(mapped), "updated_at": ago(hours=2).isoformat()},
               "metrics": {"summary": "Twelve go-lives a quarter.", "evidence_activity_id": str(call), "updated_at": ago(hours=2).isoformat()}}  # fmt: skip
    await db_session.execute(text("UPDATE deals SET qualification = CAST(:q AS jsonb) WHERE id = :id"), {"q": __import__("json").dumps({"meddpicc_details": details}), "id": deal_id})
    sent = await evidence.inputs(db_session, await db_session.get(DealRecord, deal_id, populate_existing=True), ago())
    assert "Dana pushes it internally." in sent and "Twelve go-lives" in sent and "lose a quarter" not in sent



async def test_one_or_two_items_left_out_are_asked_for_again_on_their_own_and_logged(monkeypatch, db_session):
    """ABBYY, 5 Nov: rather than failing the read, the items an answer left out are asked for once more, alone."""
    ae, _, account = await _scene(db_session)
    noted = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Loosing deals to competiors because of long imple cycles", "updated_at": ago(hours=4).isoformat()}}}
    deal_id = await make_deal(db_session, account, name="ABBYY again", stage="demo_done", assigned_to_id=ae, qualification=noted)
    fake = FakeAi({"identify_pain": {"supports": 1, "why": "They lose deals to long implementations."}}, left_out=("identify_pain", "champion"))
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) is None
    await db_session.commit()
    assert len(fake.calls) == 2 and fake.calls[1]["tools"][0]["input_schema"]["properties"]["items"]["required"] == ["identify_pain", "champion"]
    assert fake.calls[0]["max_tokens"] == evidence.MAX_TOKENS == 8_000
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    [pain] = readiness.check(deal.qualification, {"identify_pain": 1})
    assert pain.ok and pain.why == "They lose deals to long implementations."
    logged = (await db_session.execute(text("SELECT outcome, error FROM ai_calls WHERE feature = 'meddpicc.evidence' ORDER BY created_at"))).all()
    assert [row.outcome for row in logged][-2:] == ["incomplete", "ok"] and "identify_pain" in logged[-2].error and "tool_use" in logged[-2].error


async def test_a_json_null_qualification_is_read_into_an_object_and_an_array_one_reads_as_it_was(monkeypatch, db_session):
    """5 Nov: the read's writer turned a JSON-null qualification into an array and appended to it on each read. It always
    writes an object now, and an array left behind reads as its objects merged, the last winning."""
    ae, _, account = await _scene(db_session)
    blank = await make_deal(db_session, account, name="Null", stage="demo_done", assigned_to_id=ae)
    await db_session.execute(text("UPDATE deals SET qualification = 'null'::jsonb WHERE id = :id"), {"id": blank})
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi())
    for _ in range(2):
        await evidence.save(db_session, blank, {"read_at": ago().isoformat(), "key": "k", "items": {}})
    assert await db_session.scalar(text("SELECT jsonb_typeof(qualification) FROM deals WHERE id = :id"), {"id": blank}) == "object"

    broken = await make_deal(db_session, account, name="Array", stage="demo_done", assigned_to_id=ae)
    old = [None, {"meddpicc": {"identify_pain": 1}}, {"meddpicc_details": {"identify_pain": {"notes": "Long go-lives.", "updated_at": ago(hours=3).isoformat()}}}, {"meddpicc_evidence": {"read_at": ago(hours=2).isoformat(), "key": "a"}}]
    await db_session.execute(text("UPDATE deals SET qualification = CAST(:q AS jsonb) WHERE id = :id"), {"q": __import__("json").dumps(old), "id": broken})
    await db_session.commit()
    deal = await db_session.get(DealRecord, broken, populate_existing=True)
    assert deal.qualification["meddpicc"] == {"identify_pain": 1} and readiness.levels_of(deal.qualification)["identify_pain"] == 1
    await evidence.save(db_session, broken, {"read_at": ago().isoformat(), "key": "b", "items": {}})
    await db_session.commit()
    healed = await db_session.scalar(text("SELECT qualification FROM deals WHERE id = :id"), {"id": broken})
    assert isinstance(healed, dict) and healed["meddpicc"] == {"identify_pain": 1} and healed["meddpicc_evidence"]["key"] == "b"
    assert healed["meddpicc_details"]["identify_pain"]["notes"] == "Long go-lives."



def _asked(fake) -> list[list[str]]:
    return [call["tools"][0]["input_schema"]["properties"]["items"]["required"] for call in fake.calls]


async def _abbyy(db_session, name):
    ae, _, account = await _scene(db_session)
    noted = {"meddpicc": {"identify_pain": 1}, "meddpicc_details": {"identify_pain": {"notes": "Loosing deals to competiors because of long imple cycles", "updated_at": ago(hours=4).isoformat()}}}
    return ae, await make_deal(db_session, account, name=name, stage="demo_done", assigned_to_id=ae, qualification=noted)


async def test_many_items_skipped_are_asked_for_again_all_then_three_at_a_time(monkeypatch, db_session):
    ae, deal_id = await _abbyy(db_session, "Skips six")
    six = tuple(GATED_FIELDS[:6])
    fake = FakeAi(left_out=six, then=[(six[:4], "tool_use")])  # all six again: four still missing; then three, then one
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) is None
    assert _asked(fake) == [list(GATED_FIELDS), list(six), list(six[:3]), [six[3]]]


async def test_an_answer_cut_off_is_asked_for_in_halves(monkeypatch, db_session):
    ae, deal_id = await _abbyy(db_session, "Cut off")
    six = tuple(GATED_FIELDS[4:])
    fake = FakeAi(left_out=six, stop_reason="max_tokens")
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) is None
    half = (len(six) + 1) // 2
    assert _asked(fake) == [list(GATED_FIELDS), list(six[:half]), list(six[half:])]


async def test_a_read_makes_at_most_four_calls_and_stops_at_the_daily_cap(monkeypatch, db_session):
    ae, deal_id = await _abbyy(db_session, "Never")
    fake = FakeAi(left_out=("identify_pain",), then=[(("identify_pain",), "tool_use")] * 9)
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) == evidence.UNFINISHED
    assert len(fake.calls) == evidence.MOST_CALLS == 4
    capped = FakeAi(left_out=("identify_pain",), then=[(("identify_pain",), "tool_use")] * 9)
    monkeypatch.setattr(ai, "claude_client", lambda: capped)
    used = iter([0, evidence.DAILY_CAP])  # under the cap as the read starts, at it after its first call

    async def used_today(session):
        return next(used)

    monkeypatch.setattr(evidence, "_used_today", used_today)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) == evidence.UNFINISHED
    assert len(capped.calls) == 1  # the cap reached after its first call: no more


def test_the_answer_is_read_whatever_shape_the_items_come_in():
    """ABBYY, 5 Nov: Haiku answered all ten items (791 tokens, stopped normally) and none were read: a shape the parser
    didn't know. Every shape a model sends is read now."""
    import json as _json

    pain = {"supports": 1, "why": "They lose deals to long implementations.", "sources": ["Rep's note", "Call", "Email", "Extra"]}
    shapes = {
        "keyed": {"items": {"identify_pain": pain}},
        "json text": {"items": _json.dumps({"identify_pain": pain})},
        "a list": {"items": [{"field": "identify_pain", **pain}]},
        "a list by name": {"items": [{"name": "Identified Pain", **pain}]},
        "labels": {"items": {"Identified Pain": pain}},
        "at the top": {"identify_pain": pain},
        "nested twice": {"items": {"items": {"identify_pain": pain}}},
        "item as text": {"items": {"identify_pain": _json.dumps(pain)}},
        "level as text": {"items": {"identify_pain": {**pain, "supports": "1"}}},
    }
    for name, said in shapes.items():
        got = evidence._clean(said)
        assert got.get("identify_pain", {}).get("supports") == 1, name
        assert got["identify_pain"]["why"] == pain["why"] and len(got["identify_pain"]["sources"]) == 3, name
    assert evidence._clean({"answer": "Pain is identified."}) == {}
    assert evidence.shape({"answer": "x"}) == "keys ['answer'], items NoneType"


async def test_a_list_shaped_answer_is_kept_in_one_call_and_an_unknown_shape_is_logged(monkeypatch, db_session):
    ae, deal_id = await _abbyy(db_session, "List shape")

    class ListAi(FakeAi):
        async def create(self, **request):
            reply = await super().create(**request)
            items = reply.content[0].input["items"]
            reply.content[0].input = {"items": [{"field": field, **item} for field, item in items.items()]}
            return reply

    fake = ListAi({"identify_pain": {"supports": 1, "why": "They lose deals to long implementations."}})
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id), ago(), user_id=ae) is None and len(fake.calls) == 1

    class Odd(FakeAi):
        async def create(self, **request):
            reply = await super().create(**request)
            reply.content[0].input = {"verdict": "fine"}
            return reply

    monkeypatch.setattr(ai, "claude_client", lambda: Odd())
    deal = await db_session.get(DealRecord, deal_id, populate_existing=True)
    deal.qualification = {**deal.qualification, "meddpicc_details": {"identify_pain": {"notes": "Changed.", "updated_at": ago().isoformat()}}}
    await db_session.commit()
    assert await evidence.read(db_session, await db_session.get(DealRecord, deal_id, populate_existing=True), ago(), user_id=ae) == evidence.UNFINISHED
    errors = (await db_session.scalars(text("SELECT error FROM ai_calls WHERE feature = 'meddpicc.evidence' AND outcome = 'incomplete'"))).all()
    assert errors and all("keys ['verdict']" in error and "stopped: tool_use" in error and "fine" not in error for error in errors)  # the shape, never what it said
