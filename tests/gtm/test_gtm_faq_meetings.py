"""FAQ suggestions from meetings: a client's questions in a speaker-labelled transcript and how the rep answered, by rules only, with the same cleaning and threshold as email."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.faq import meetings_source as source
from gtm.modules.faq import service, suggest
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.mailboxes.privacy import UnsyncedMailboxesRecord
from tests.gtm.factories import insert_row, make_account, make_deal
from tests.gtm.test_gtm_faq import two_threads
from tests.gtm.test_gtm_faq_bell import bells
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

Q = ["Does Beacon support single sign on for our team?", "How long does the onboarding usually take for a new team?", "Can Beacon connect to our existing document storage?"]
A = [
    "Yes, Beacon supports single sign on with the major identity providers, and your admin sets it up during onboarding.",
    "Most teams are working within a few weeks, and the onboarding is done together with your admin in short sessions.",
    "Yes, there are connectors for the common document stores, and the setup is done together during onboarding.",
]


def transcript(order=(0, 1, 2), tail=""):
    """The real Gemini shape with synthetic text: BOM, CRLF, a summary first, standalone timestamp lines, plain 'Full Name: text' turns, a stray character before a name, an unlabelled continuation line and a short client interjection."""
    lines = ["\ufeffMeeting notes", "Attendees: Rep Alpha, Guest Beta", "* Onboarding: they talked about rollout.", "Action items:", "* Rep Alpha: send the follow up.", "", "00:00:03", "", "", "Rep Alpha: Thanks for joining everyone, shall we begin with a quick walk through?"]
    for n, i in enumerate(order):
        lines += [f"0{n}:10:00", "", "", f"Guest Beta: Right, that is helpful. {Q[i]}", "Guest Beta: Right." if n == 1 else "", f"\u00d2Rep Alpha: {A[i]}" if n == 2 else f"Rep Alpha: {A[i]}", "continuing on the same turn with a little more detail."]
    return "\r\n".join(lines) + tail


async def call(session, *, owner=None, text_=None, internal=False, workspace=None, attendees=None, days=2, rep_name="Rep Alpha"):
    domain = f"globex{uuid.uuid4().hex[:6]}.com"
    account = await make_account(session, name="Globex", domain=domain)
    people = attendees or [{"name": rep_name, "email": "rep.alpha@beacon.li"}, {"name": "Guest Beta", "email": f"guest.beta@{domain}"}]
    at = now() - timedelta(days=days)
    meeting = await insert_row(
        session, "meetings", title="Demo", status="completed", meeting_type="demo", manually_linked=False, is_internal=internal, created_at=at, scheduled_at=at,
        company_id=account, owner_user_id=owner, attendees=people, **({"workspace": workspace} if workspace else {}),
    )  # fmt: skip
    deal = await make_deal(session, account, name="Globex - Beacon")
    if text_ is not None:
        await session.execute(
            text("INSERT INTO deal_cycle_meetings (meeting_id, deal_id, scheduled_at, ends_at, is_first, notes_state, notes_source, notes_text, created_at) VALUES (:m, :d, :at, :at, false, 'found', 'gemini', :t, :at)"),
            {"m": meeting, "d": deal, "at": at, "t": text_},
        )
    await session.flush()
    return meeting


async def two_calls(session, owner, **fields):
    await call(session, owner=owner, text_=transcript(), **fields)
    await call(session, owner=owner, text_=transcript((2, 0, 1)), **fields)


async def pending(session):
    return list((await session.scalars(select(FaqSuggestionRecord))).all())


async def test_three_questions_asked_in_two_calls_become_suggestions_from_meetings(db_session):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    assert await suggest.run(db_session, now()) == 3
    rows = await pending(db_session)
    assert {r.added_via for r in rows} == {"meeting"} and {r.asked_count for r in rows} == {2} and {r.question for r in rows} == set(Q)
    assert all(r.workspace == "both" and len(r.rep_answer) > 60 and "Guest" not in r.rep_answer for r in rows)
    assert await suggest.last_sources(db_session) == [("email", 0, None), ("meetings", 3, None)]
    checked = (await service.page(db_session, admin)).last_checked
    assert checked.found == 3 and [(s.source, s.found, s.error) for s in checked.sources] == [("email", 0, None), ("meetings", 3, None)]
    assert [r.title for r in await bells(db_session, admin.user_id)] == ["3 new FAQ suggestions to review"], "one bell for the combined count"


async def test_a_question_asked_once_is_a_single_call_suggestion_when_the_rep_answers_at_length(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    assert await suggest.run(db_session, now()) == 3
    rows = await pending(db_session)
    assert {r.added_via for r in rows} == {"single_call"} and {r.asked_count for r in rows} == {1}


async def test_a_short_answer_asked_once_gives_nothing_and_there_is_no_character_door(db_session):
    rep = await rep_actor(db_session)
    long_but_few_words = "Yes, " + "Antidisestablishmentarianism " * 3 + "works."
    text_ = transcript().replace(A[0], long_but_few_words * 3)
    text_ = text_.replace(A[1], "Quite soon after we start.").replace(A[2], "Yes there are connectors for the common stores.")
    await call(db_session, owner=rep.user_id, text_=text_)
    assert await suggest.run(db_session, now()) == 0, "under 25 words (the first is over 300 characters but 12 words)"


async def test_single_call_suggestions_are_capped_at_five_a_run(db_session):
    rep = await rep_actor(db_session)
    topics = ["billing exports", "sandbox environments", "audit trails", "mobile access", "email templates", "role permissions", "report scheduling", "data retention"]
    for topic in topics:
        body = transcript().replace(Q[0], f"Does Beacon support {topic} for our whole team?").replace(Q[1], "Is there anything else to think about?").replace(Q[2], "Is there anything more to think about?")
        body = body.replace(A[0], f"Yes, Beacon supports {topic} and your admin sets it up during onboarding together with the team in short sessions over a few weeks.")
        await call(db_session, owner=rep.user_id, text_=body)
    await suggest.run(db_session, now())
    assert len([r for r in await pending(db_session) if r.added_via == "single_call"]) <= 5


async def test_an_internal_and_an_ignored_call_give_nothing(db_session):
    rep = await rep_actor(db_session)
    owner = rep.user_id
    await two_calls(db_session, owner, internal=True)
    ignored = await call(db_session, owner=owner, text_=transcript())
    await db_session.execute(text("INSERT INTO meeting_ignores (id, meeting_id, created_by_id, created_at) VALUES (:i, :m, :u, :n)"), {"i": uuid.uuid4(), "m": ignored, "u": owner, "n": now()})
    await call(db_session, owner=owner, text_=transcript(), days=3)  # the other, with the ignored one that makes two
    await db_session.flush()
    assert await suggest.run(db_session, now()) == 3
    assert {r.asked_count for r in await pending(db_session)} == {1}, "the internal and the ignored one leave a single call: nothing asked twice"


async def test_a_not_synced_reps_calls_are_never_read(db_session):
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)
    row = await db_session.get(UnsyncedMailboxesRecord, 1)
    if row is None:
        db_session.add(UnsyncedMailboxesRecord(id=1, user_ids=[str(rep.user_id)]))
    else:
        row.user_ids = [str(rep.user_id)]
    await db_session.flush()
    assert await source.candidates(db_session, now()) == [] and await suggest.run(db_session, now()) == 0


async def test_a_text_with_a_single_label_or_none_gives_nothing(db_session):
    rep = await rep_actor(db_session)
    plain = "Guest Beta: they asked how long onboarding takes and whether Beacon supports single sign on for the team. We explained both at length."
    await call(db_session, owner=rep.user_id, text_=plain)
    await call(db_session, owner=rep.user_id, text_=plain)
    assert len(source.turns_of(plain)) == 1 and await suggest.run(db_session, now()) == 0


async def test_a_cut_transcript_ends_on_a_question_without_failing(db_session):
    rep = await rep_actor(db_session)
    cut = "\r\n00:09:00\r\n\r\nGuest Beta: And one more thing, can Beacon connect to our existing document"
    await call(db_session, owner=rep.user_id, text_=transcript() + cut + "?")
    await call(db_session, owner=rep.user_id, text_=transcript((0, 1)) + cut)
    assert await suggest.run(db_session, now()) == 3
    assert sorted(r.asked_count for r in await pending(db_session)) == [1, 2, 2], "the cut last question has no answer and is left out"


async def test_one_source_failing_does_not_stop_the_other_and_says_why(db_session, monkeypatch):
    rep = await rep_actor(db_session)
    await two_threads(db_session, rep)

    async def broken(session, when):
        raise RuntimeError("transcripts table unreadable")

    monkeypatch.setattr(source, "read", broken)
    assert await suggest.run(db_session, now()) == 1
    assert await suggest.last_sources(db_session) == [("email", 1, None), ("meetings", 0, "RuntimeError: transcripts table unreadable")]


async def test_email_failing_does_not_stop_meetings(db_session, monkeypatch):
    rep = await rep_actor(db_session)
    await two_calls(db_session, rep.user_id)

    async def broken(session, when, partner=None):
        raise ValueError("no mail")

    monkeypatch.setattr(suggest, "_candidates", broken)
    assert await suggest.run(db_session, now()) == 3
    assert await suggest.last_sources(db_session) == [("email", 0, "ValueError: no mail"), ("meetings", 3, None)]


def test_which_side_a_speaker_is_on():
    ours, theirs = source.sides([{"name": "Rep Alpha", "email": "rep.alpha@beacon.li"}, {"name": "Guest Beta", "email": "guest.beta@globex.com"}], {"jo team"}, {"beacon.li"})
    assert source.side_of("Rep Alpha", ours, theirs, True) == "ours" and source.side_of("Guest Beta", ours, theirs, True) == "theirs"
    assert source.side_of("Guest", ours, theirs, True) == "theirs", "a first name only one side has"
    assert source.side_of("Someone Else", ours, theirs, True) == "theirs", "nobody on our side by that name, and the call has outsiders"
    assert source.side_of("Someone Else", ours, theirs, False) is None, "no outsider on the invite: unsure means no"


def test_questions_are_real_questions_with_enough_words():
    assert source.questions_in("Right. Okay? Does Beacon support single sign on for our team? Make sense?") == ["Does Beacon support single sign on for our team?"]
    assert [t.speaker for t in source.turns_of(transcript())] == ["Rep Alpha", "Guest Beta", "Rep Alpha", "Guest Beta", "Rep Alpha", "Guest Beta", "Rep Alpha"]


FRAGMENTS = ["anyone else we waiting for?", "so that's why we can review the whole thing?", "in terms of what it's doing at the moment?", "and how does it work?", "you know what I mean, right?", "yeah so that makes sense to you?", "Does it cost around 20 dollars for each user per month?", "Can you hear me and see my screen okay now?", "it is what it is and they are the ones?"]


def test_fragments_and_backchannel_are_not_questions():
    for fragment in FRAGMENTS:
        assert source.questions_in(fragment) == [], fragment
    assert source.questions_in("And how does the rollout work for a team like ours?") == ["And how does the rollout work for a team like ours?"]


def test_the_real_gemini_shape_reads_and_a_cut_or_summary_only_text_is_fine():
    turns = source.turns_of(transcript())
    assert turns[0].speaker == "Rep Alpha" and all(t.speaker in {"Rep Alpha", "Guest Beta"} for t in turns), "summary ignored, stray char before a name tolerated"
    assert "continuing on the same turn" in turns[2].text
    assert source.turns_of("\ufeffNotes\r\n* Topic: a summary only\r\nAction items:\r\n* Do a thing") == []
    assert [t.speaker for t in source.turns_of("[00:01:02] Rep Alpha: hello there\n**Guest Beta**: a longer reply")] == ["Rep Alpha", "Guest Beta"], "the older shape"


def test_names_match_by_first_and_last_token_in_any_case():
    ours, theirs = source.sides([{"name": "REP  alpha", "email": "r@beacon.li"}, {"name": "Guest Q Beta", "email": "g@globex.com"}], set(), {"beacon.li"})
    assert source.side_of("Rep Alpha", ours, theirs, True) == "ours" and source.side_of("guest beta", ours, theirs, True) == "theirs"


def test_a_client_interjection_is_skipped_and_a_client_question_ends_the_search():
    ours, theirs = {"rep alpha"}, {"guest beta"}
    q = Q[0]
    turns = [source.Turn("Guest Beta", q), source.Turn("Guest Beta", "Okay got it."), source.Turn("Rep Alpha", A[0])]
    assert len(source.pairs_of([source.Turn("Guest Beta", q), source.Turn("Rep Alpha", A[0])], ours, theirs, True)) == 1
    assert len(source.pairs_of(turns, ours, theirs, True)) == 1
    blocked = [source.Turn("Guest Beta", q), source.Turn("Guest Beta", Q[1]), source.Turn("Rep Alpha", A[1])]
    assert [p[0] for p in source.pairs_of(blocked, ours, theirs, True)] == [Q[1]]


async def test_a_call_with_no_turns_is_counted_not_an_error(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_="\ufeffNotes\r\n* Topic: a summary only with no transcript below")
    await call(db_session, owner=rep.user_id, text_=transcript(), days=3)
    await suggest.run(db_session, now())
    assert await suggest.last_extras(db_session) == {"email": {}, "meetings": {"calls": 2, "no_turns": 1, "cut": 0, "notes_text": 1, "tldv": 0, "cut_at_cap": 0, "partner_calls": 0}}
    assert [e for _, _, e in await suggest.last_sources(db_session)] == [None, None]


async def test_calls_cut_at_the_cap_are_counted(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=(transcript() + "\r\n" + "Guest Beta: filler words go here and here. " * 1200)[:40000])
    await suggest.run(db_session, now())
    assert (await suggest.last_extras(db_session))["meetings"]["cut"] == 1
    assert (await service.page(db_session, await admin_actor(db_session))).last_checked.sources[1].cut == 1


def test_a_heading_in_notes_is_not_a_speaker():
    assert source.turns_of("Notes: they asked about onboarding.\nAction items: send the deck.") == []


# --- text source: notes_text and tl;dv are a fallback to each other (Rakesh, 19 Nov) ---


def segments(order=(0, 1, 2)):
    out = [{"speaker": "Rep Alpha", "text": "Thanks for joining everyone, shall we begin?"}]
    for i in order:
        out += [{"speaker": "Guest Beta", "text": Q[i]}, {"speaker": "Rep Alpha", "text": A[i]}]
    return out


async def recording(session, meeting, segs, *, paired=True):
    """A tl;dv recording row (its own meeting row, paired to the calendar call by time and attendees) holding transcript segments."""
    row = (await session.execute(text("SELECT company_id, scheduled_at, attendees FROM meetings WHERE id = :i"), {"i": meeting})).one()
    return await insert_row(session, "meetings", title="Demo recording", status="completed", meeting_type="demo", manually_linked=False, is_internal=False, created_at=row.scheduled_at, scheduled_at=row.scheduled_at,
                            company_id=row.company_id, attendees=row.attendees, external_source="tldv", research_data={"tldv": {"transcript": {"data": segs}}})  # fmt: skip


async def reading(session):
    return await source.read(session, now())


def test_the_model_facing_caps_stay_at_forty_thousand_and_storage_is_larger():
    from gtm.modules.dealcycle import payload, vocabulary

    assert vocabulary.MAX_NOTES_CHARS == 40_000 and vocabulary.NOTES_STORE_CHARS == 120_000
    assert payload.MAX_NOTES_CHARS == 40_000, "the deal-cycle payload still cuts what it sends a model at 40,000"


async def test_notes_cut_at_the_cap_fall_back_to_tldv(db_session):
    rep = await rep_actor(db_session)
    cut = (transcript((0,)) + "\r\n" + "Guest Beta: filler words go here and here. " * 1200)[:40000]
    meeting = await call(db_session, owner=rep.user_id, text_=cut)
    await recording(db_session, meeting, segments())
    got = await reading(db_session)
    assert (got.calls, got.tldv, got.notes_text, got.cut_at_cap, got.cut) == (1, 1, 0, 1, 0), "one call, read from tl;dv, counted once"
    assert {c.question for c in got.found} == set(Q) or len(got.found) == 3


async def test_notes_cut_at_the_cap_with_no_tldv_stay_cut(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=(transcript() + "\r\n" + "Guest Beta: filler words go here and here. " * 1200)[:40000])
    got = await reading(db_session)
    assert (got.calls, got.notes_text, got.tldv, got.cut_at_cap, got.cut) == (1, 1, 0, 0, 1)


async def test_empty_notes_use_tldv(db_session):
    rep = await rep_actor(db_session)
    meeting = await call(db_session, owner=rep.user_id, text_="")
    await recording(db_session, meeting, segments())
    got = await reading(db_session)
    assert (got.calls, got.tldv, got.notes_text, got.no_turns) == (1, 1, 0, 0) and len(got.found) == 3


async def test_a_summary_only_text_uses_tldv(db_session):
    rep = await rep_actor(db_session)
    meeting = await call(db_session, owner=rep.user_id, text_="﻿Notes\r\n* Topic: a summary only with no transcript below")
    await recording(db_session, meeting, segments())
    got = await reading(db_session)
    assert (got.calls, got.tldv, got.no_turns) == (1, 1, 0)


async def test_no_tldv_uses_the_notes(db_session):
    rep = await rep_actor(db_session)
    await call(db_session, owner=rep.user_id, text_=transcript())
    got = await reading(db_session)
    assert (got.calls, got.notes_text, got.tldv, got.cut_at_cap, got.cut) == (1, 1, 0, 0, 0) and len(got.found) == 3


async def test_both_present_the_one_with_more_turns_is_read_and_the_call_counts_once(db_session):
    rep = await rep_actor(db_session)
    meeting = await call(db_session, owner=rep.user_id, text_=transcript((0,)))
    await recording(db_session, meeting, segments((0, 1, 2)))
    got = await reading(db_session)
    assert (got.calls, got.tldv, got.notes_text) == (1, 1, 0), "tl;dv has more turns"
    other = await call(db_session, owner=rep.user_id, text_=transcript((0, 1, 2)), days=3)
    await recording(db_session, other, segments((0,)))
    got = await reading(db_session)
    assert (got.calls, got.tldv, got.notes_text) == (2, 1, 1), "the notes have more turns on the second call, and nothing is double counted"
    assert got.sources() == {"notes_text": 1, "tldv": 1, "cut_at_cap": 0, "still_cut": 0}


async def test_a_tldv_recording_with_no_calendar_twin_is_read_and_does_not_stop_the_source(db_session):
    """Prod, 25 Nov: a recording that is its own call (no calendar meeting beside it) made the whole meetings read fail with "Could not locate column 'research_data'"."""
    rep = await rep_actor(db_session)
    alone = await call(db_session, owner=rep.user_id, text_="")
    await db_session.execute(text("UPDATE meetings SET external_source = 'tldv', research_data = CAST(:data AS jsonb) WHERE id = :id"), {"id": alone, "data": '{"tldv": {"transcript": {"data": %s}}}' % __import__("json").dumps(segments())})
    got = await reading(db_session)
    assert (got.calls, got.tldv) == (1, 1) and len(got.found) == 3
