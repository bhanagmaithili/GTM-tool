"""A6-1 second half: a G2 review closes the one matching open Review ask, by company name, once. Declined or finished asks, ambiguous or unknown names and anonymous reviews change nothing. A fake G2 stands in."""
from __future__ import annotations

from datetime import date, datetime

import httpx
from sqlalchemy import select

from gtm.integrations.g2 import G2
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.tool_sync import g2_asks
from gtm.modules.tool_sync.g2_spec import SPEC
from tests.gtm.factories import make_account

WEEK = date(2026, 11, 9)  # Monday; its Sunday is the 15th
NOW = datetime(2026, 11, 17, 6, 0)


def _ask(account, status="asked", kind="review"):
    return Ask(account_id=account, kind=kind, status=status, asked_on=date(2026, 10, 20))


def _review(company, day=date(2026, 11, 12), rid="r1"):
    return {"id": rid, "day": day, "company": company}


def test_names_match_after_case_punctuation_and_legal_endings():
    assert g2_asks.norm("Acme, Inc.") == g2_asks.norm("ACME corp") == "acme" and g2_asks.norm("Blue Sky Software LLC") == "blue sky software" and g2_asks.norm(None) == ""


async def test_a_review_from_the_company_closes_its_one_open_ask_with_a_note_and_a_repeat_changes_nothing(db_session):
    acme, other = await make_account(db_session, name="Acme Inc"), await make_account(db_session, name="Other Co")
    ask, untouched = _ask(acme), _ask(other)
    db_session.add_all([ask, untouched])
    await db_session.flush()
    counts = await g2_asks.close_for(db_session, [_review("ACME, inc.")], WEEK, NOW)
    assert counts == {"g2_reviews_matched": 1, "g2_asks_closed": 1}
    await db_session.refresh(ask)
    assert ask.status == "done" and ask.outcome_on == date(2026, 11, 12) and ask.outcome_by_id is None and "G2 review from ACME, inc." in ask.outcome_note and "r1" in ask.outcome_note
    assert untouched.status == "asked"
    assert await g2_asks.close_for(db_session, [_review("Acme")], WEEK, NOW) == {"g2_reviews_matched": 1, "g2_asks_closed": 0}  # no longer open: nothing again


async def test_a_quiet_ask_closes_but_a_declined_or_finished_one_is_a_persons_decision_and_stays(db_session):
    quiet = await make_account(db_session, name="Quiet Co")
    declined = await make_account(db_session, name="Declined Co")
    done = await make_account(db_session, name="Done Co")
    asks = [_ask(quiet, "no_response"), _ask(declined, "declined"), _ask(done, "done")]
    db_session.add_all(asks)
    await db_session.flush()
    await g2_asks.close_for(db_session, [_review("Quiet", rid="a"), _review("Declined", rid="b"), _review("Done", rid="c")], WEEK, NOW)
    assert [a.status for a in asks] == ["done", "declined", "done"] and asks[1].outcome_note is None


async def test_unknown_ambiguous_anonymous_and_other_week_reviews_and_other_kinds_of_ask_change_nothing(db_session):
    twin1, twin2, case = await make_account(db_session, name="Twin Ltd"), await make_account(db_session, name="Twin LLC"), await make_account(db_session, name="Case Co")
    asks = [_ask(twin1), _ask(twin2), _ask(case, kind="case_study")]
    db_session.add_all(asks)
    await db_session.flush()
    reviews = [_review("Twin"), _review("Nobody At All"), _review(None), _review("Case", day=date(2026, 11, 16))]  # the last is the next Monday: outside the week
    assert await g2_asks.close_for(db_session, reviews, WEEK, NOW) == {"g2_reviews_matched": 0, "g2_asks_closed": 0}
    assert [a.status for a in asks] == ["asked", "asked", "asked"]
    assert await g2_asks.close_for(db_session, [_review("Case")], WEEK, NOW) == {"g2_reviews_matched": 1, "g2_asks_closed": 0}  # a case-study ask is not a review ask


async def test_an_account_with_two_open_review_asks_is_left_for_a_person(db_session):
    account = await make_account(db_session, name="Busy Co")
    asks = [_ask(account), _ask(account)]
    db_session.add_all(asks)
    await db_session.flush()
    assert await g2_asks.close_for(db_session, [_review("Busy")], WEEK, NOW) == {"g2_reviews_matched": 1, "g2_asks_closed": 0}
    assert [a.status for a in asks] == ["asked", "asked"]


async def test_the_specs_pull_reads_the_clients_reviews_and_the_dry_run_keeps_nothing(db_session):
    account = await make_account(db_session, name="Pull Co")
    ask = _ask(account)
    db_session.add(ask)
    await db_session.flush()

    class Fake:
        async def reviews(self):
            return [_review("Pull Co")]

    assert await SPEC.pull(db_session, Fake(), WEEK) == {"g2_reviews_matched": 1, "g2_asks_closed": 1}
    assert (await db_session.scalars(select(Ask.status))).one() == "done"


async def test_the_real_client_reads_survey_responses_public_and_moderated_only_across_pages_and_never_matches_on_a_person():
    """The live v1 shape (probe 19 Nov): survey-responses with star_rating/is_public/submitted_at/moderated_at/user_name and no company."""
    pages = []

    def handler(request: httpx.Request) -> httpx.Response:
        pages.append((request.url.path, request.url.params.get("page[number]")))
        assert request.url.path == "/api/v1/products/99/survey-responses"
        number = int(request.url.params["page[number]"])
        row = lambda i, day, **kw: {"id": str(i), "attributes": {"star_rating": 5, "title": "t", "is_public": True, "submitted_at": f"{day}T08:00:00Z", "moderated_at": f"{day}T09:00:00Z", "user_name": "Pat Reviewer", **kw}}  # noqa: E731
        if number == 1:
            return httpx.Response(200, json={"data": [row(i, "2026-11-0%d" % (1 + i % 9)) for i in range(100)]})
        return httpx.Response(200, json={"data": [row(500, "2026-11-12"), row(501, "2026-11-13", is_public=False), row(502, "2026-11-14", moderated_at=None), row(503, "bad-date")]})

    client = G2("TOK", "99", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    reviews = await client.reviews()
    assert [p for _, p in pages] == ["1", "2"] and len(reviews) == 101  # 100 + the one public, moderated, dated row of page 2
    assert reviews[0] == {"id": "500", "day": date(2026, 11, 12), "company": None}  # newest first; the reviewer's name is not a company
    assert "501" not in {r["id"] for r in reviews} and "502" not in {r["id"] for r in reviews}


async def test_a_review_with_no_company_closes_no_ask(db_session):
    """No company in the response: the sync closes nothing; a person marks the ask received."""
    db_session.add(_ask(await make_account(db_session, name="Acme Inc")))
    await db_session.flush()
    assert await g2_asks.close_for(db_session, [{"id": "500", "day": date(2026, 11, 12), "company": None}], WEEK, NOW) == {"g2_reviews_matched": 0, "g2_asks_closed": 0}


async def test_the_real_client_reads_each_reviews_company_and_asks_g2_once_for_both_uses():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        rows = [{"id": "9", "attributes": {"submitted_at": "2026-11-12T08:00:00Z", "reviewer_company_name": "Acme Inc"}}, {"id": "8", "attributes": {"submitted_at": "2026-11-10T08:00:00Z"}}]
        return httpx.Response(200, json={"data": rows})

    client = G2("TOK", "99", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await client.reviews() == [{"id": "9", "day": date(2026, 11, 12), "company": "Acme Inc"}, {"id": "8", "day": date(2026, 11, 10), "company": None}]
    assert await client.review_days() == [date(2026, 11, 12), date(2026, 11, 10)] and len(seen) == 1
