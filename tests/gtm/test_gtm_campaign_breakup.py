"""A funnel row opened by channel, then by rep (Rakesh, 15 Nov 2026): the lines add up to the row, and a number on a line opens its people."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.analytics import campaign_channels
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.vocabulary import MANUAL_TASK
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row
from tests.gtm.test_gtm_campaign_funnel import an_admin, contact_in, get, replied
from tests.gtm.test_gtm_outreach import call_step, connect_step, email_step, message_step, rep_actor, sequence_with

COLUMNS = ("sent", "replies", "positive", "negative", "other", "meetings", "meetings_at_account", "dials", "connected")


async def mixed(session, rep) -> tuple[uuid.UUID, dict[int, uuid.UUID]]:
    sequence = await sequence_with(session, rep, [email_step(0), call_step(0), connect_step(0), message_step(0)], name=f"Mixed {uuid.uuid4().hex[:4]}")
    steps = (await session.scalars(select(StepRecord).where(StepRecord.sequence_id == sequence).order_by(StepRecord.order))).all()
    return sequence, {number: step.id for number, step in enumerate(steps, start=1)}


async def touch(session, enrollment: EnrollmentRecord, steps: dict[int, uuid.UUID] | None, number: int, kind: str, ago_hours: float, *, status: str = "sent", **fields) -> RunRecord:
    at = utc_now_naive() - timedelta(hours=ago_hours)
    run = await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == number).execution_options(populate_existing=True))
    if run is None:
        run = RunRecord(enrollment_id=enrollment.id, step_number=number, kind=kind, status=status, created_at=at, updated_at=at)
        session.add(run)
    run.kind, run.status, run.done_at, run.step_id = kind, status, at if status in ("sent", "done") else None, steps.get(number) if steps else None
    for name, value in fields.items():
        setattr(run, name, value)
    await session.flush()
    return run


def adds_up(row: dict, lines: list[dict]) -> None:
    for column in COLUMNS:
        assert sum(line[column] for line in lines) == row[column], column


async def opened(api, user, *parents: str, role: str = "admin", **params) -> dict:
    body = await get(api, user, "/breakup", role=role, parent=list(parents), **params)
    return {one["parent"]: one["channels"] for one in body["breakups"]} | {"rep_level": body["rep_level"]}


async def test_a_campaign_row_opens_by_channel_then_by_rep_and_every_line_adds_up(api, db_session):
    await an_admin(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    sequence, steps = await mixed(db_session, rep)
    ann, _, mine = await contact_in(db_session, rep, sequence, "Ann")
    await touch(db_session, mine, steps, 1, "email", 50)
    await touch(db_session, mine, steps, 2, "call", 40, status="done")
    await insert_row(db_session, "activities", type="call", contact_id=ann, call_outcome="Connected", created_at=utc_now_naive() - timedelta(hours=40, minutes=2))
    await touch(db_session, mine, steps, 3, "linkedin", 30)
    await insert_row(db_session, "contact_linkedin_link", contact_id=ann, user_id=rep.user_id, status="connected", source="watchtower", updated_at=utc_now_naive())
    await touch(db_session, mine, steps, 4, "linkedin", 20)
    await replied(db_session, mine, 10, tone="positive")
    _, _, theirs = await contact_in(db_session, other, sequence, "Bob")
    await touch(db_session, theirs, steps, 1, "email", 50)
    await touch(db_session, theirs, steps, 2, "call", 45, status="done")
    await touch(db_session, theirs, steps, 3, "linkedin", 30)
    _, _, nobody = await contact_in(db_session, rep, sequence, "Cy")
    nobody.sender_id = None
    await touch(db_session, nobody, steps, 1, "email", 50)
    _, _, early = await contact_in(db_session, rep, sequence, "Di")
    await replied(db_session, early, 5, tone="negative")  # a reply with nothing sent before it: no channel
    await db_session.commit()

    row = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    assert (row["sent"], row["replies"]) == (8, 2)  # calls are in Sent now
    parent = f"{sequence}~all"
    lines = (await opened(api, rep.user_id, parent))[parent]
    assert [line["label"] for line in lines] == ["Email", "Call", "LinkedIn connect", "LinkedIn message", "Not recorded"]
    adds_up(row, lines)
    by = {line["label"]: line for line in lines}
    assert (by["Email"]["sent"], by["Call"]["sent"], by["LinkedIn connect"]["sent"], by["LinkedIn message"]["sent"]) == (3, 2, 2, 1)
    assert by["Call"]["note"] == "1 connected" and by["Call"]["connected"] == 1  # from the call record, not the step
    assert by["LinkedIn connect"]["note"] == "1 accepted · 1 pending"
    assert (by["LinkedIn message"]["replies"], by["LinkedIn message"]["positive"]) == (1, 1)  # the reply counts at the last message before it
    assert (by["Not recorded"]["sent"], by["Not recorded"]["replies"], by["Not recorded"]["negative"], by["Not recorded"]["channel"]) == (0, 1, 1, None)
    for line in lines:
        adds_up(line, line["reps"])
    assert sorted(r["label"] for r in by["Email"]["reps"])[-1] == "Not recorded" or [r["label"] for r in by["Email"]["reps"]][-1] == "Not recorded"
    assert next(r for r in by["LinkedIn connect"]["reps"] if r["key"].endswith(str(rep.user_id)))["note"] == "1 accepted · 0 pending"

    # A number on a line opens exactly the people it counts.
    for line in (by["Email"], by["Call"], *by["Email"]["reps"]):
        listed = await get(api, rep.user_id, f"/{sequence}/people", measure="sent", key=line["key"])
        assert listed["total"] == line["sent"], line["key"]
    listed = await get(api, rep.user_id, f"/{sequence}/people", measure="positive", key=by["LinkedIn message"]["key"])
    assert listed["total"] == 1

    # A step row opens the same way, and so does All campaigns; several rows come back from one call.
    step, everything = f"{sequence}~step:1:email:", "all~all"
    both = await opened(api, rep.user_id, step, everything)
    assert [line["label"] for line in both[step]] == ["Email"] and both[step][0]["sent"] == 3 and both[step][0]["key"] == "step:1:email:|ch:email"
    total = (await get(api, rep.user_id, "/funnel"))["total"]
    adds_up(total, both[everything])


async def test_a_linkedin_step_done_by_hand_counts_once_its_task_is_ticked(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence, steps = await mixed(db_session, rep)
    now = utc_now_naive()
    for first, status in (("Ann", "completed"), ("Bob", "open")):
        contact, _, enrollment = await contact_in(db_session, rep, sequence, first)
        task = await insert_row(
            db_session, "tasks", title="Connect on LinkedIn", entity_type="contact", entity_id=contact, task_type="manual", status=status, priority="medium", source="cadence",
            completed_at=now - timedelta(hours=3) if status == "completed" else None, created_at=now, updated_at=now,
        )  # fmt: skip
        await touch(db_session, enrollment, steps, 3, "linkedin", 6, status="skipped", outcome=MANUAL_TASK, task_id=task)
    await db_session.commit()
    parent = f"{sequence}~all"
    (line,) = (await opened(api, rep.user_id, parent))[parent]
    assert (line["label"], line["sent"], line["note"]) == ("LinkedIn connect", 1, "0 accepted · 1 pending")


async def test_a_linkedin_touch_with_no_step_and_a_new_kind_of_touch_each_get_their_own_line(api, db_session):
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence, _ = await mixed(db_session, rep)
    _, _, enrollment = await contact_in(db_session, rep, sequence, "Ann")
    await touch(db_session, enrollment, None, 1, "linkedin", 9)
    await touch(db_session, enrollment, None, 2, "whatsapp", 8, status="done")
    await touch(db_session, enrollment, None, 3, "fax", 7, status="done")
    await db_session.commit()
    parent = f"{sequence}~all"
    lines = (await opened(api, rep.user_id, parent))[parent]
    assert [(line["label"], line["sent"]) for line in lines] == [("LinkedIn, type not recorded", 1), ("WhatsApp", 1), ("Fax", 1)]
    assert campaign_channels.label(None) == "Not recorded"


async def test_someone_who_only_sees_their_own_campaigns_gets_channels_and_no_reps(api, db_session):
    await an_admin(db_session)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    sequence, steps = await mixed(db_session, rep)
    _, _, mine = await contact_in(db_session, rep, sequence, "Ann")
    _, _, theirs = await contact_in(db_session, other, sequence, "Bob")
    await touch(db_session, mine, steps, 1, "email", 5)
    await touch(db_session, theirs, steps, 1, "email", 5)
    await db_session.commit()
    parent = f"{sequence}~all"
    own = await opened(api, rep.user_id, parent, role="ae", depth="rep")
    assert own["rep_level"] is False and [(line["sent"], line["reps"]) for line in own[parent]] == [(1, [])]
    everyone = await opened(api, rep.user_id, parent)
    assert everyone["rep_level"] is True and everyone[parent][0]["sent"] == 2 and len(everyone[parent][0]["reps"]) == 2
    channels_only = await opened(api, rep.user_id, parent, depth="channel")
    assert channels_only["rep_level"] is False and channels_only[parent][0]["reps"] == []


async def test_sent_counts_every_kind_of_touch_and_never_a_to_do_or_a_hand_off(api, db_session):
    """Rakesh, 15 Nov: one rule (sequences.touch_kinds). A kind counts unless it is written down as not a touch, so a new one counts by itself."""
    from gtm.modules.sequences import rules, touch_kinds

    assert not touch_kinds.is_touch("task") and not touch_kinds.is_touch("instantly") and touch_kinds.is_touch("carrier_pigeon")
    assert {"email", "call", "linkedin", "whatsapp", "imessage", "video_pitch"} <= set(touch_kinds.kinds()) and "voicemail" not in touch_kinds.kinds()
    assert rules.TOUCHES == touch_kinds.kinds()
    await an_admin(db_session)
    rep = await rep_actor(db_session)
    sequence, _ = await mixed(db_session, rep)
    _, _, enrollment = await contact_in(db_session, rep, sequence, "Ann")
    for number, kind in enumerate(("email", "call", "whatsapp", "imessage", "video_pitch", "task", "instantly", "carrier_pigeon"), start=1):
        await touch(db_session, enrollment, None, number, kind, 9 - number, status="done")
    await db_session.commit()
    row = next(r for r in (await get(api, rep.user_id, "/funnel"))["campaigns"] if r["id"] == str(sequence))
    assert row["sent"] == 6
    parent = f"{sequence}~all"
    lines = (await opened(api, rep.user_id, parent))[parent]
    assert [line["label"] for line in lines] == ["Email", "Call", "WhatsApp", "iMessage", "Video pitch", "Carrier pigeon"]
    assert all(line["sent"] == 1 for line in lines)


async def test_partnerships_campaigns_use_the_same_sent(db_session):
    from gtm.modules.analytics import campaign_funnel
    from gtm.modules.analytics.window import Window
    from gtm.modules.sequences.models import SequenceRecord
    from gtm.platform import workspace

    rep = await rep_actor(db_session)
    sequence, _ = await mixed(db_session, rep)
    _, _, enrollment = await contact_in(db_session, rep, sequence, "Pat")
    for number, kind in enumerate(("email", "call", "whatsapp", "task"), start=1):
        await touch(db_session, enrollment, None, number, kind, 9 - number, status="done")
    (await db_session.get(SequenceRecord, sequence)).workspace = workspace.PARTNER
    await db_session.flush()
    now = utc_now_naive()
    workspace.scope(db_session, workspace.PARTNER)
    found = await campaign_funnel.funnel(db_session, Window(now - timedelta(days=7), now + timedelta(minutes=1)), [])
    assert [(row.id, row.sent) for row in found.campaigns if row.id == sequence] == [(sequence, 3)]
